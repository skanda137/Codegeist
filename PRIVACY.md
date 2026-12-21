# Privacy Policy: Verified Test-Gap Agent

_Last updated: 21 December 2026_

Verified Test-Gap Agent ("the app") is a Forge app for Bitbucket Cloud built for Atlassian Codegeist 2026 by Skanda, Arjun and Ithihas. This page explains what data the app handles.

## What the app reads
When a user presses **Find untested changes** on a pull request, the app reads, through Bitbucket's API, the pull request's identifiers (workspace, repository, pull request number, source and destination commits) and its diff.

## What is sent to our service
The app sends **only identifiers** (workspace, repository, pull request number and the Forge installation ID) to our analysis service. It does not send user tokens, passwords, or the names or email addresses of users.

Our service then clones the **public** repository from bitbucket.org, runs its tests in an isolated sandbox, and stores the analysis result (the untested lines found and the tests generated) so that the panel can display it.

## Third-party processing
To write tests, our service sends the relevant source code and test context to **NVIDIA Nemotron models through Nebius Token Factory**. Only public repository code is processed. The service accepts public repositories only.

## Storage and retention
- Analysis results and job records are stored on our server (Microsoft Azure, East Asia region).
- Cloned repositories are deleted after each analysis.
- We keep results for the duration of the Codegeist judging period and delete the service and all stored data when it ends.

## What we don't do
We do not sell data, show ads, track users, or use any data for purposes other than displaying analysis results in the pull request panel.

## Contact
Questions or deletion requests: skanda.del@gmail.com
