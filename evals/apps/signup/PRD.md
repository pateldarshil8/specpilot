# JoinUp Product Requirements

## Purpose

JoinUp is a tiny fictional sign-up page used to test an agentic QA tool. It has a single page (`/`) with one form. No account is ever really created and all data is synthetic.

## Email

- The email must contain an @ and a dot in the domain part. An address such as ana@example is rejected with the message "Enter a valid email address".
- The address taken@example.com is already registered. Using it is rejected with the message "That email is already registered".

## Password

- The password must have at least 8 characters. A password of 7 characters (for example abc1234) is rejected with the message "Password must be at least 8 characters". A password of exactly 8 characters is accepted.
- The password field hides the characters that are typed.
- The confirmation must match the password. Otherwise the message "Passwords do not match" is shown.

## Terms

- The terms checkbox must be ticked. Without it the form is rejected with the message "You must accept the terms".

## Confirmation

- When the form is valid, the banner "Account created" appears within 3 seconds of pressing **Create account**.

## Security

- Passwords are never stored in plain text and never sent by email.
