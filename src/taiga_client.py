"""
Client for interacting with the Taiga (Chaquén) REST API.

This module provides a lightweight wrapper around the Taiga REST API,
handling authentication and exposing helper methods to retrieve the
authenticated user's projects and assigned User Stories for a range of
sprints.
"""

import os
import re

import requests


# Seconds to wait for each Taiga API request.
DEFAULT_TIMEOUT = 30

# Matches sprint slugs such as ``sprint-6-2026``, ``sprint-06-2026`` or
# ``sprint-0006-2026``, capturing the sprint number and the year.
SPRINT_SLUG_PATTERN = re.compile(r"^sprint-0*(\d+)-(\d{4})")


class TaigaAPIError(Exception):
    """
    Raised when the Taiga API returns an unsuccessful response.

    Attributes:
        status_code (int): HTTP status code returned by the API.
        body (str): Raw response body, useful for debugging.
    """

    def __init__(self, status_code, body):
        super().__init__(f"{status_code}: {body}")
        self.status_code = status_code
        self.body = body


class TaigaClient:
    """
    Lightweight client for the Taiga (Chaquén) REST API.

    The client manages authentication and provides convenience methods
    for retrieving the authenticated user's assigned User Stories within
    a range of sprints.

    Authentication is performed using username and password credentials.
    Once authenticated, all subsequent requests reuse the same HTTP
    session.
    """

    def __init__(self, base_url=None, timeout=DEFAULT_TIMEOUT):
        """
        Initialize the API client.

        Args:
            base_url (str, optional):
                Base URL of the Taiga REST API. If omitted, the value of
                the ``TAIGA_URL`` environment variable is used.

            timeout (int, optional):
                Seconds to wait for each API request.

        Raises:
            ValueError:
                If no base URL is provided and the ``TAIGA_URL``
                environment variable is not defined.
        """

        self.base_url = base_url or os.getenv("TAIGA_URL")
        self.timeout = timeout

        if not self.base_url:
            raise ValueError(
                "TAIGA_URL is not configured. Define it in the .env "
                "file or provide the base_url argument."
            )

        # Endpoints are concatenated to the base URL, so it must end
        # with a slash (e.g. ``https://host/api/v1/``).
        if not self.base_url.endswith("/"):
            self.base_url += "/"

        self.session = requests.Session()

    def _get_auth_token(self, username, password):
        """
        Authenticate against the Taiga API.

        The authentication token returned by the API is stored in the
        current HTTP session and automatically included in subsequent
        requests.

        Args:
            username (str):
                Taiga username or email.

            password (str):
                Taiga password.

        Returns:
            str:
                Bearer authentication token.

        Raises:
            TaigaAPIError:
                If authentication fails.
        """

        credentials = {
            "username": username,
            "password": password,
            "type": "normal",
        }

        raw_token = self._request("POST", "auth", json=credentials)["auth_token"]
        auth_token = f"Bearer {raw_token}"

        self.session.headers["Authorization"] = auth_token

        return auth_token

    def _request(self, method, endpoint, **kwargs):
        """
        Execute an HTTP request against the Taiga API.

        This helper automatically prefixes the endpoint with the
        configured base URL and reuses the authenticated HTTP session.

        Args:
            method (str):
                HTTP method.

            endpoint (str):
                API endpoint relative to the configured base URL.

            **kwargs:
                Additional keyword arguments forwarded to
                ``requests.Session.request``.

        Returns:
            dict | list:
                Parsed JSON response.

        Raises:
            TaigaAPIError:
                If the request is unsuccessful.
        """

        kwargs.setdefault("timeout", self.timeout)

        response = self.session.request(
            method=method.upper(),
            url=self.base_url + endpoint,
            **kwargs,
        )

        if not response.ok:
            raise TaigaAPIError(response.status_code, response.text)

        return response.json()

    def get_current_user(self):
        """
        Retrieve information about the authenticated user.

        Returns:
            dict:
                User information returned by the API.

        Raises:
            TaigaAPIError:
                If the request fails.
        """

        print("Retrieving authenticated user information...")

        return self._request("GET", "users/me")

    def get_user_projects(self, user_id):
        """
        Retrieve the projects associated with a user.

        Args:
            user_id (int):
                Authenticated user identifier.

        Returns:
            list[int]:
                Project identifiers.

        Raises:
            TaigaAPIError:
                If the request fails.
        """

        print("Retrieving user projects...")

        projects = self._request(
            "GET",
            f"projects?member={user_id}",
        )

        return [project["id"] for project in projects]

    def get_sprint_user_story_ids(
        self,
        project_ids,
        sprint_start,
        sprint_end,
        sprint_year,
    ):
        """
        Retrieve the User Story IDs belonging to a range of sprints.

        Every milestone (open or closed) of every project provided is
        inspected, and those whose slug falls within
        ``sprint_start..sprint_end`` (inclusive) of ``sprint_year`` are
        kept. Closed milestones are included on purpose: past sprints in
        the range are usually already closed in Taiga.

        Args:
            project_ids (list[int]):
                Project identifiers.

            sprint_start (int):
                First sprint number of the range (inclusive).

            sprint_end (int):
                Last sprint number of the range (inclusive).

            sprint_year (int):
                Year the sprints belong to.

        Returns:
            list[tuple[int, int]]:
                ``(sprint_number, story_id)`` pairs for every User Story
                found in the requested sprints.

        Raises:
            TaigaAPIError:
                If any API request fails.
        """

        print("Retrieving sprint User Story IDs...")

        story_ids = []

        for project_id in project_ids:
            milestones = self._request(
                "GET",
                f"milestones?project={project_id}",
            )

            for milestone in milestones:
                sprint_number = self._sprint_number_in_range(
                    milestone["slug"],
                    sprint_start,
                    sprint_end,
                    sprint_year,
                )

                if sprint_number is None:
                    continue

                story_ids.extend(
                    (sprint_number, story["id"])
                    for story in milestone["user_stories"]
                )

        return story_ids

    @staticmethod
    def _sprint_number_in_range(
        milestone_slug,
        sprint_start,
        sprint_end,
        sprint_year,
    ):
        """
        Return the sprint number of a milestone if it is in the range.

        Leading zeros in the sprint number are ignored. Therefore,
        ``sprint-6-2026`` and ``sprint-06-2026`` are treated as
        equivalent.

        Args:
            milestone_slug (str):
                Milestone slug returned by the API.

            sprint_start (int):
                First sprint number of the range (inclusive).

            sprint_end (int):
                Last sprint number of the range (inclusive).

            sprint_year (int):
                Expected sprint year.

        Returns:
            int | None:
                The milestone's sprint number if it belongs to the
                requested range and year; otherwise ``None``.
        """

        match = SPRINT_SLUG_PATTERN.match(milestone_slug)

        if not match:
            return None

        number, year = (int(group) for group in match.groups())

        if year == sprint_year and sprint_start <= number <= sprint_end:
            return number

        return None

    def get_assigned_user_stories(self, story_ids, user_id):
        """
        Retrieve the User Stories assigned to the authenticated user.

        Args:
            story_ids (list[tuple[int, int]]):
                ``(sprint_number, story_id)`` pairs, as returned by
                ``get_sprint_user_story_ids``.

            user_id (int):
                Authenticated user identifier.

        Returns:
            list[dict]:
                Assigned User Stories sorted by sprint and reference.
                Each dictionary contains the sprint number, story ID,
                reference number, subject and description.

        Raises:
            TaigaAPIError:
                If any API request fails.
        """

        print("Retrieving assigned User Stories...")

        assigned_stories = []

        for sprint_number, story_id in story_ids:
            story = self._request(
                "GET",
                f"userstories/{story_id}",
            )

            if user_id in story["assigned_users"]:
                assigned_stories.append(
                    {
                        "sprint": sprint_number,
                        "id": story["id"],
                        "ref": story["ref"],
                        "subject": story["subject"],
                        "description": story.get("description") or "",
                    }
                )

        assigned_stories.sort(key=lambda s: (s["sprint"], s["ref"]))

        return assigned_stories

    def get_my_sprint_stories(
        self,
        sprint_start,
        sprint_end,
        sprint_year,
        username,
        password,
    ):
        """
        Retrieve the authenticated user's assigned User Stories for a
        range of sprints within one year.

        This method executes the complete workflow:

        - Authenticate the user.
        - Retrieve the authenticated user's information.
        - Retrieve the user's projects.
        - Locate the sprints in the requested range.
        - Retrieve the sprints' User Stories.
        - Filter the stories assigned to the authenticated user.

        Args:
            sprint_start (int):
                First sprint number of the range (inclusive).

            sprint_end (int):
                Last sprint number of the range (inclusive). Use the
                same value as ``sprint_start`` for a single sprint.

            sprint_year (int):
                Year the sprints belong to.

            username (str):
                Taiga username or email.

            password (str):
                Taiga password.

        Returns:
            list[dict]:
                Assigned User Stories sorted by sprint (see
                ``get_assigned_user_stories``).

        Raises:
            ValueError:
                If ``sprint_start`` is greater than ``sprint_end``.

            TaigaAPIError:
                If authentication or any API request fails.
        """

        if sprint_start > sprint_end:
            raise ValueError("The first sprint cannot be after the last one.")

        self._get_auth_token(username, password)

        user_id = self.get_current_user()["id"]

        project_ids = self.get_user_projects(user_id)

        story_ids = self.get_sprint_user_story_ids(
            project_ids,
            sprint_start,
            sprint_end,
            sprint_year,
        )

        return self.get_assigned_user_stories(
            story_ids,
            user_id,
        )
