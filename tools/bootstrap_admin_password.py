import argparse
from getpass import getpass

from app.admin.auth import get_auth


def main():
    parser = argparse.ArgumentParser(
        description="Set the initial password of an existing admin account"
    )
    parser.add_argument("account")
    args = parser.parse_args()
    password = getpass("Initial password (12–1024 characters): ")
    if not 12 <= len(password) <= 1024:
        parser.error("Password length must be between 12 and 1024 characters")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    if not get_auth().setup_password(args.account, password):
        parser.error("An active account without a password is required")
    print(
        "Initial password set. The account must enroll a second factor on first sign-in."
    )


if __name__ == "__main__":
    main()
