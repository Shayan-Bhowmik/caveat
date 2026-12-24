# Explained in plain words

## T00: Project setup
**What was built**
- `scripts/footprint.sh` lists what is on the PC outside this folder. It ran once before anything was installed. Comparing with it later shows what is new
- `env.sh` points every download cache and temp folder inside this project, turns on the project's own Python, and prints `Ready` only after checking them
- `scripts/cleanup.sh` previews what would be deleted. Deleting needs `--delete`, a marker file, Caveat's own `CLAUDE.md` and a typed confirmation
- `caveat doctor` says what the PC still needs
- GitHub runs the style check and tests on Windows and Linux for every push

**Why:** Shayan wants one delete to remove the whole project, and tools such as pip and Hugging Face normally leave gigabytes in the user folder.

**Interview questions**
1. **How do you know nothing leaked outside the folder?** I recorded the PC before the first install, and I can compare with it at any time. It lists folders, programs, Python and npm packages, and names of environment variables. It only looks at the top levels of the usual places, so a file deep inside an existing folder could be missed.
2. **What stops the clean-up script from deleting the wrong folder?** It takes no path, so it can only delete the folder it sits in. It also needs a marker file and Caveat's `CLAUDE.md`, and the exact words typed. There is a test for each refusal, using throwaway projects.
3. **Why does `env.sh` ask Python to check the settings, not the shell?** Git Bash rewrites some paths when it starts a Windows program. Python sees the values that pip and the other tools will really get.
