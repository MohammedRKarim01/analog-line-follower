# Before publishing: owner checklist

The repository is complete and verified (`make verify`). These steps need the robot, LTspice or your GitHub account, so they are left to you.

1. **Take the Rev C readings** (about 15 minutes with the MS8233D). The list is in [data/todo_measurements.csv](../data/todo_measurements.csv), T01–T07. Add each reading to [data/measurements.csv](../data/measurements.csv). If a value differs from its estimate in `design/parameters.py`, update the estimate, mark it `measured`, and run `make all`.
2. **Add 3–4 sharp photos**: top view, underside with the sensors at ~3 mm, and each breadboard. Put them in `media/photos/` and reference them in the README.
3. **Open the LTspice files once** in LTspice (`hardware/ltspice/LineFollower_full.asc`), run them, and note the LTspice version in `hardware/ltspice/README.md`.
4. **Use your GitHub no-reply email in the history** (otherwise your personal address is published):
   ```bash
   git config user.email "<id>+<username>@users.noreply.github.com"
   git rebase --root --exec 'git commit --amend --no-edit --reset-author'
   ```
5. **Create the GitHub repo and push**, then:
   - enable the live CI badge (the commented line at the top of `README.template.md`, then `python3 tools/render_docs.py`);
   - rebuild the PDF with working links: `REPO_URL=https://github.com/<user>/<repo> python3 tools/render_docs.py --pdf`.
6. Optional: decide whether to use your full name in the README footer, LICENSE and report.
