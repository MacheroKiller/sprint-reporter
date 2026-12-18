"""
Application entry point.

Prompts the user for a range of sprints within a year and for Taiga
credentials, retrieves the user stories assigned to the authenticated
user in those sprints, and generates a report using the AI reporting
service.
"""

from pathlib import Path

import requests
from dotenv import load_dotenv

from ia_connection import IaConnection
from taiga_client import TaigaAPIError, TaigaClient
from utils.cli_input import read_int, read_password, read_str


# The .env file lives in the project root, one level above ``src/``.
# Resolving it from this file makes the script work from any directory.
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def read_sprint_range():
    """
    Prompt for the first and last sprint of the report.

    Asks again until the last sprint is not lower than the first one.
    Enter the same number twice to report a single sprint.

    Returns:
        tuple[int, int]:
            ``(sprint_start, sprint_end)``, both inclusive.
    """

    while True:
        sprint_start = read_int("From sprint #: ", "Sprint number must be a number.")
        sprint_end = read_int("To sprint #: ", "Sprint number must be a number.")

        if sprint_start <= sprint_end:
            return sprint_start, sprint_end

        print("The last sprint must be greater than or equal to the first one.")


def main():
    """
    Execute the sprint reporting workflow.

    The workflow performs the following steps:

    - Load configuration from the project's ``.env`` file.
    - Read the sprint range (first and last sprint) and the year.
    - Read the user's Taiga credentials.
    - Authenticate against Taiga.
    - Retrieve the user stories assigned to the authenticated user
      within the specified sprints.
    - Generate an AI-based sprint summary if user stories are found.

    Returns:
        None
    """
    load_dotenv(ENV_PATH)

    # Fail fast on missing configuration, before asking for credentials.
    try:
        client = TaigaClient()
        ia_report = IaConnection()
    except ValueError as e:
        print(f"Configuration error: {e}")
        return

    sprint_start, sprint_end = read_sprint_range()
    sprint_year = read_int("Year of the sprints: ", "Sprint year must be a number.")
    user_email = read_str("Username / Email: ", "Invalid argument.")
    user_password = read_password("Password: ")

    try:
        user_stories = client.get_my_sprint_stories(
            sprint_start,
            sprint_end,
            sprint_year,
            user_email,
            user_password,
        )
    except (TaigaAPIError, requests.RequestException) as e:
        print(f"Could not retrieve the information from Taiga: {e}")
        return

    print(f"Number of stories assigned to user: {len(user_stories)}")

    if not user_stories:
        print("No user stories were found for the selected sprints.")
        return

    print(f"Generating report with {ia_report.provider} ({ia_report.model})...")

    try:
        sprint_report = ia_report.generate_report(user_stories)
    except (requests.RequestException, KeyError) as e:
        print(f"Could not generate the report with {ia_report.provider}: {e}")
        return

    print(f"Report:\n{sprint_report}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelled.")
