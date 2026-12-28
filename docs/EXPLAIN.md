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

## T01: Local model
**What was built**
- Two download scripts that carry on after a dropped connection and refuse a file whose SHA-256 is wrong
- `caveat model start`, `stop` and `status`, which run llama.cpp's server on this PC only
- A small client that sends a conversation to the model and reads back text or tool calls
- A scripted fake model, so tests need no graphics card
- A speed test for speed, graphics memory and valid tool calls

**Why:** every test repeats an agent many times. A local model makes that free and private, and fixed versions keep results comparable.

**Interview questions**
1. **Why check the SHA-256 of a model file?** A damaged or swapped file could still load and give slightly different answers. The hash proves everyone tests with exactly the same model.
2. **How do you avoid stopping the wrong program?** I save the server's process number, but Windows reuses those numbers. So before stopping it, I check that the number still belongs to the server program. A test covers this.
3. **Does a fixed seed make the model repeatable?** Not fully. The seed fixes the random choices, but running several requests together can change tiny rounding errors and so the text. That's why Caveat compares groups of runs, not single ones.

## T02: Refund agent
**What was built**
- A small agent that decides on refunds: the model picks a tool, the tool answers, and this repeats until the model is done
- Its rules in `prompt.txt`, numbered so that an edit can be blamed by line
- Five fake shop tools that share one shop, so nothing real is paid or sent
- Eight customer cases with the correct result written down
- `scripts/run_agent.py`, which runs the cases and prints the steps

**Why:** Caveat needs a working agent to break. If the agent failed often by itself, nobody could tell whether an edit made it worse.

**Interview questions**
1. **How do you decide whether a run was correct?** I compare what the agent did, meaning refunds paid and customers messaged, with the result written down for that case. I don't judge its wording, because that changes in every run.
2. **How do you know the written answers are right?** A test works each one out again from the order and the policy, without the model. A mistake in a case makes that test fail.
3. **Why let the fake shop accept a wrong refund?** A tool that refuses would hide the mistake. I want to see what the agent tried to do, and because the shop is fake, nothing is lost.
