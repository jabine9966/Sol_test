# QwenPaw deployment checklist

Use this as a short execution checklist; do not ask the model to write the collector code.

1. Clone `https://github.com/jabine9966/Sol_test.git` on the Linux host.
2. Confirm the default branch is `main`.
3. Enter `tools/binance_collector`.
4. Copy `.env.example` to `.env`; set `REPO_DIR` to the absolute Sol_test clone path. Do not print or upload credentials.
5. Run `./install.sh`.
6. Run `./run_once.sh`; inspect all seven dataset statuses and the manifest.
7. Confirm local history files are under `tools/binance_collector/var/history` and are not staged by Git.
8. Configure Git push authentication using the server's secure credential store or SSH deploy key with write access to main. Do not put the token in a command, URL, or repository file.
9. Run `./upload_latest.sh` from an environment with `REPO_DIR` exported after confirming the snapshot set is valid.
10. Verify the files in `data/binance/latest/` on GitHub.
11. Only after manual testing succeeds, run `bash setup_scheduler.sh`.
12. Report exact output, failed endpoints, cron timezone and last successful upload. Collection runs every 5 minutes; GitHub commits are intentionally limited to 15-minute boundaries (00/15/30/45 Beijing time). Do not modify the existing light-server trigger schedule.

Important: collector.py currently performs API acquisition and local snapshot/history writing. GitHub upload is a separate step by design. Wire upload_latest.sh into the successful cron flow only after the first manual run and Git authentication are verified.
