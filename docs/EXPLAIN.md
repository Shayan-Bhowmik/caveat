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

## T03: Break it by hand
**What was built**
- Four small prompt edits: two planned breaks, one subtle and one harmless
- `scripts/try_change.py`, which runs the original and a changed prompt on every case and prints both pass rates and the first step that usually differs
- An estimate of how long the whole benchmark will take, from the measured speed

**Why:** before building the tool, this shows that the problem is real. One small edit made the agent pay 200 instead of 160 every time, and it still wrote a polite message.

**Interview questions**
1. **Did anything surprise you?** Yes. I told the agent to read the policy only if unsure, and expected it to break. It didn't, because two later rules still mention the policy. That's why the benchmark measures each change and doesn't trust my guess.
2. **Why isn't the overall pass rate enough?** One edit took a case from 10 of 10 to 0 of 10, but the total only fell from 79 to 70 of 80. Looking at the total alone could miss it, so each case has to be judged by itself.
3. **How do you find the step where behaviour changed?** At each step I look at what most runs do. The first step where most old runs do one thing and most new runs do another is reported. Single odd runs are ignored.

## T04: Recording
**What was built**
- `caveat record`, which runs the agent on every case and saves each run as a file
- A session that hands the agent a recorded model and recorded tools. Connecting the refund agent took one new file with 8 lines of code, and the agent itself didn't change
- `caveat.toml`, which says what each tool may do: only read, change something, or use a fake
- Secret removal, which every run must pass through before it is saved

**Why:** T05 replays these recordings, so an edited agent can be tested without calling the real tools again.

**Interview questions**
1. **How do you keep secrets out of the files?** One function saves runs, and it always cleans them first. It looks for known shapes, such as API keys, emails and card numbers, and for fields with names like "password". Tests plant made-up secrets in every place that is saved and then search every file. A secret in an unknown shape can still slip through, so users can add their own patterns.
2. **Why not replace every email with the same word?** Then two customers would look the same, and replay could give one customer's answer to the other. Each secret gets its own code, made with a random key that stays on the PC.
3. **What if the agent hides an error from the model server?** The session remembers it and stops the recording. Otherwise a server problem would be saved as the agent's behaviour and spoil the comparison.

## T05: Replay
**What was built**
- Replay: the model runs for real, but tool answers come from the recording or from a fake. If neither has an answer, the run stops. Since T13, this also holds for tools that only read
- `caveat record` now also replays the unchanged agent, as a fair baseline for later tests
- A replay score: how many answers were recorded, how many came from fakes, and how many runs had to stop
- `scripts/check_replay.py`, which compares live and replayed results

**Why:** an edited agent can be tested again and again without sending emails or paying money, and both versions get the same answers to the same questions.

**Interview questions**
1. **How do you know that replay never makes something up?** There are only two places an answer can come from: a saved run or the developer's own fake. Without either, the run stops. The real tools are dropped when the session starts, so a call through the session can't reach them. T08 adds a guard for agents that go around the session. A test tries many calls and checks where each answer came from.
2. **What if the agent catches the stop signal?** The signal isn't a normal error, so `except Exception` doesn't catch it. Even if the agent catches everything, the session remembers and marks the run.
3. **Why run the fake when you already have a recorded answer?** The fake is where refunds and messages are kept. If it were skipped, the final state would miss them. It also notices when an earlier step was different, so the recorded answer no longer fits.

## T06: Checks
**What was built**
- A rules file for each agent: what it must do, what it must never do, allowed inputs, the format of the final reply, and limits
- A check of every run against those rules and the expected final state, with a plain reason for each failure
- A comparison that finds the first step where two groups of runs do something different

**Why:** "it failed" doesn't help anyone. "The refund amount should be 160, but is 200, first different at step 4" tells a developer where to look.

**Interview questions**
1. **Why not ask an AI whether the run was good?** It could be wrong, and nobody could check why it decided that. Rules give the same answer every time, and each failure has a reason that can be explained.
2. **What if someone misspells a rule?** The test stops with an error. A rule about a tool that doesn't exist would never apply, so the test would look fine without checking anything.
3. **How do you find the step that changed, if agents are random?** I compare how common each action is at each step. An action must become much more or much less common, by at least half of the runs. Small shifts and different wording are ignored.

## T07: Verdicts
**What was built**
- A verdict for each case and for the whole test: Pass, Block or Unsure, with a reason
- A step that adds runs only where the answer is unclear: 5, then 10, then 20
- A simulation that makes up agents with known pass rates and counts how often the verdict is wrong

**Why:** agents are random, so one failed run doesn't prove a break. The verdict has to separate a real drop from bad luck, and say so when it can't.

**Interview questions**
1. **Why not just use a 5% test?** One 5% test is wrong 5% of the time when nothing changed. With eight cases, each looked at up to three times, those errors add up. So each case gets a much stricter limit, and a simulation checks that a whole suite stays under 5%.
2. **What does the tool miss?** Small drops. In a suite of eight cases, a 50-point drop in one case is blocked 85% of the time, but a 30-point drop only 21%. Most of the rest are Unsure, and 27% pass. More runs would catch more, but take longer.
3. **What happens to a run that left the recording?** Nobody knows how it would have ended. To block, I assume it would have passed. To pass, I assume it would have failed. So an unknown result can only lead to Unsure.

## T08: The full test command
**What was built**
- `caveat test`: runs the old and the new agent against the same recording, and says Pass, Block or Unsure, with the step and the reason
- `caveat.lock`: the verdict, with a fingerprint of every tested file. `caveat verify` fails if one of them changed later
- `caveat init`: a starter project with the refund agent
- A release file for GitHub, which can publish to PyPI without a stored password
- After a strict review: a guard that stops real actions during a test, and an error if a recorded case or rule was removed

**Why:** the parts from T04 to T07 are only useful when one command joins them. The lock lets GitHub check that a result belongs to the code, without needing a graphics card.

**Interview questions**
1. **How do you run two versions of the same agent?** Each version gets a copy of its files and its own process. In one process, the second version would get the modules of the first, and the test would compare an agent with itself.
2. **Can someone cheat with `caveat.lock`?** Yes, it's a text file, so someone could edit it by hand. It catches mistakes, such as forgetting to test again after an edit. It isn't a security check, and the README should say so.
3. **What can this test not see?** A change inside a tool that only looks things up. Its answers come from the recording, so the new code never runs. Caveat shows a note when code changed, and recording again covers it.
4. **What if the changed agent calls a real tool directly?** During a test, Python reports network connections, other programs and file changes before they happen, and Caveat stops them. If the agent answers a tool call without the session, the run stops and counts as unknown, which counts against a Pass. This catches mistakes. It isn't a sandbox against someone who tries to get around it.
5. **What was wrong with your first practice result?** The labels and the tests used the same seeds, so Caveat mostly judged the runs that had decided the label. I kept that result, wrote down why it was too kind, and gave the labels their own seeds.

## T09: Splitting a change into edits
**What was built**
- A way to split a change into small edits: prompt lines, tool descriptions, settings, the model choice and blocks of code
- A way to build the agent with any mix of those edits, in its own folder
- A check that skips a mix that can't run, and says why

**Why:** to find the guilty edit, T10 has to test the agent with only some of the edits. That only works if every mix is built exactly right and the developer's own files are never touched.

**Interview questions**
1. **Why not use the blocks that Git shows?** They are too big. Git puts six changed prompt lines next to each other in one block, so blame could only say "one of these six". I compare the lines inside a block and match each old line with its new version.
2. **How do you know that the mixes are right?** Each edit remembers its place in the old text, so one edit can't move another. Tests make hundreds of random changes and check that all edits give exactly the new version, none give the old one, and a mix has only the chosen edits.
3. **What if half of a code change can't run?** Then it says nothing about the prompt or the model, so it must not be tested. Caveat loads each mix first and looks for names that don't exist. It can't catch everything: some mistakes only show while the agent runs.

## T10: Blame finder
**What was built**
- `caveat blame`: after a Block, it finds the edit that broke the agent and shows the evidence
- A search that tests half of the edits, keeps the guilty half and repeats
- Two confirmations: the agent breaks with only that edit, and works with all edits except that one
- Answers for two guilty edits, and an honest "couldn't tell"
- A simulation with made-up agents whose guilty edit is known

**Why:** this is the main feature. After changing six lines, "it's broken" leaves a developer with six suspects. Blame leaves one, with proof.

**Interview questions**
1. **Why halving, and not one test for each edit?** Eight edits need three halvings, not eight tests. Testing each edit alone would also miss two edits that only break the agent together.
2. **The runs are random. How can you trust the answer?** The search may make a mistake, so its result is only a suspect. Then two strict tests must agree: only that edit breaks the agent, and removing it fixes the agent. In the simulation, a wrong edit was named in at most 0.3% of the changes with a guilty edit.
3. **When does it fail?** With small breaks. If the pass rate falls by 80 points, it finds the edit in almost every simulated case. If it falls by only 30, it often says "couldn't tell", because 20 runs can't prove such a small difference.

## T11: Report
**What was built**
- `caveat report`, which turns the last test into one web page that opens without internet
- `report.json`, the same content as data, in a documented format with a version number
- A viewer in plain JavaScript and CSS. The website will use the same one for shared reports
- Four sample reports made from real runs

**Why:** a verdict in a terminal is gone when the window closes. A page can be read calmly, sent to a colleague, and shows the proof: the guilty line, both lists of steps and the pass rates.

**Interview questions**
1. **An agent can write anything. What if it writes a script?** It is shown as plain text. The viewer never turns text into HTML, and the data can't close the script tag it is stored in. The page also has a browser policy that runs only the viewer's own script, by its hash. I tested it with a report full of scripts.
2. **Why is there a version number in the file?** People will open old reports in newer viewers. If the format changes, the viewer can say that it can't read the file, and doesn't show something wrong.
3. **How do you keep a report from leaking the user's prompt?** It has only the edits and up to three lines around the guilty one, never the saved copy of the agent. Secrets are removed once more, before long texts are cut, because half of a key wouldn't be recognised.

## T12: Two more agents
**What was built**
- A calendar assistant that books, moves and cancels meetings for one person
- A file organiser that sorts an inbox by what is in the files, not by their names
- Fake tools, numbered rules and eight cases for each, with every expected answer worked out a second time by a test
- `scripts/check_agent.py`, which measures any agent and then runs the normal `caveat` commands on a copy of it

**Why:** a tool that was only tried on one agent may only work for that one. The new agents differ on purpose: one must end with JSON, the other handles several files in one run.

**What the check showed:** on the calendar agent, Caveat blocked the break and blamed the right line. On the files agent, one break was only Unsure, because the changed agent looked up a path that was never recorded. Caveat doesn't invent that answer. A second break was blocked and blamed correctly, but this time the harmless change was Unsure.

**Interview questions**
1. **Did the agents work right away?** No. The calendar assistant kept booking and cancelling, because nothing told it when it was finished. A last step, sending one message, solved most of that. Small models also need tools for arithmetic, so a tool works out the end time.
2. **Isn't it cheating to change a case that fails?** Not for these agents, because they are the test material and not the thing being measured. A case that fails before any edit can't show that an edit broke it. I wrote down each case that I changed.
3. **How do you know the final numbers aren't lucky?** I improved the agents with one set of seeds and measured them once with another set. Ten runs per case is still a small number, so 10 of 10 doesn't mean that a case never fails.

## T13: The benchmark
**What was built**
- 90 planned changes to the three agents: 60 breaks and 30 harmless ones. All can be read in `bench/CHANGES.md`
- 28 spares, for planned changes that turn out differently
- `bench/label.py`, which runs every changed agent live and measures what the change really does. Then it splits the changes into tuning and final ones, and puts together 20 changes with six edits each
- A better rule for lookups: if the recording has no answer, the agent's fake gives one

**Why:** I can't claim that Caveat finds breaks without knowing which changes are breaks. My own opinion isn't enough, because a planned break sometimes breaks nothing. So the label comes from 30 runs per case, before Caveat sees the change.

**Interview questions**
1. **Isn't it unfair to test a tool on breaks you wrote yourself?** It is a limit, and I say so. To reduce it, labels come from data and not from my plan, the final changes stay untouched until the settings are locked, and I included four breaks of a kind that Caveat mostly can't see.
2. **Why not simply use every break that I planned?** Some break nothing, because the model finds another way. Of 68 breaks that I labelled, 4 were harmless and 4 were unclear. One harmless rewording even broke the agent. Counting those as missed breaks would be wrong, and so would counting a harmless change that really breaks something as a false alarm.
3. **How do you prove that you didn't adjust the labels later?** Labels and split are pushed to a public repo before the settings are tuned. The split file also holds a fingerprint of every file that a label depends on, and the scripts refuse to go on if one changed.

## T14: Tune and lock
**What was built**
- `bench/methods.py`: three simple methods and EvalView, to compare Caveat with
- `bench/tune.py`, which runs the 30 tuning changes and picks the settings by a fixed rule
- `bench/settings.lock.json`: the chosen settings, with a fingerprint of the code, the agents, the labels and the models
- `bench/final.py`, the final test. It refuses to start if anything in the lock changed, and it runs only once

**Why:** settings can be adjusted until the results look good. So the rule for choosing them was written down before any run, only 30 changes may be used for it, and the other 60 stay untouched until everything is locked.

**A problem found while tuning:** the model sometimes hits its length limit in the middle of a tool call. The server then refuses the whole conversation. Caveat first blamed the server and stopped. Now the run counts as a crash of the agent, because the agent really can't go on. Real server problems still stop the test, so they are never counted against the agent.

**What the review found:** two ways in which a test could still do something real. Code that runs while the agent loads was not guarded, and `asyncio` on Windows connects in a way that Python doesn't report. Both are closed, with tests that try exactly that. The lock now also covers the model files, llama.cpp and all installed packages.

**Interview questions**
1. **Why did you compare with simple methods?** Without them, a good score means little. If one run per case were just as good, nobody would need Caveat. Every method gets the same saved runs, so the difference comes from the method and not from luck.
2. **Isn't the comparison with EvalView unfair?** It has limits, and I name them. I use its strict comparison on my saved runs, with up to five baselines, and its options are tuned by the same rule as Caveat's. I don't use its default mode, because that needs an AI judge or hand-written expectations. So I can't say that Caveat is better than EvalView as a whole.
3. **How do I know that you ran the final test only once?** The settings and labels are in the public repo before the result. The script refuses a second run and notices edited files. I could still cheat on my own PC, so the honest answer is that the public dates and the saved runs make it checkable, not impossible.
4. **You wrote a tuning rule and then didn't follow it. Why?** All candidates scored the same, so the rule fell back on "fewest runs". That rewards a tool for giving up early: in the simulation, the rule's choice would have passed 60% of 30-point drops, against 27% with the old limits. I kept the old limits, which are from before the benchmark existed. I decided it before the final test, and the lock file shows both. The lesson: a rule should also contain what must not get worse.

## T15: Final test
**What was built**
- `bench/score.py`, which turns the saved runs of the final test into the published score, without a model
- A list of every miss, false alarm, Unsure and wrong blame, with the facts of each
- A check of the named step against the labelling runs, which Caveat never saw
- Notes that always stand next to the score, such as how large the breaks are

**The result:** Caveat blocked 36 of 40 breaks and none of the 20 harmless changes. It named the right edit in 18 of 20 changes with several edits. Three breaks were missed, all inside tools that only read, because replay never runs that code. One was Unsure. Every one is explained in `bench/RESULTS.md`.

**Why:** a score is only worth something if others can check it. So the script judges every saved run again, compares that with what the test night said, and publishes any difference. It was written first, because it is easy to choose a flattering way of counting once the numbers are known.

**Interview questions**
1. **Simple methods caught 38 breaks and Caveat only 36. Why use Caveat?** Because of the false alarms. Comparing one run with one also stopped 17 of 20 harmless changes, and looking only at the final answer stopped 7. A check that often cries wolf gets ignored. Caveat stopped none, and it says which edit is guilty. The price is about six times as many runs.
2. **Why do you show two ranges?** 60 changes sound like a lot, but they were tested on only three agents, and all tests of one agent share its old runs. The simple range treats every change as its own test, so it is too sure of itself. The cautious one treats the agents as three groups and is much wider. The truth about new agents is closer to the cautious one.
3. **What do you do with Unsure?** It has its own column. For a break, it isn't counted as caught. For a harmless change, it isn't counted as a false alarm. If I hid it, someone could get a perfect score by always saying Unsure.
4. **How do you know the right step without asking a person?** From the 30 labelling runs of each version, which are separate from the test. The right step is the first one where the wrong runs differ from the original ones. The weak point is that the same comparison code finds both, so this shows that the answer is stable, not that a person would agree.

## T16: Website base and Product page
**What was built**
- `web/`, a Next.js site with the shared menu, footer, fonts and page changes, and the Product page
- Five toy-like helpers, one for each part of Caveat, and a small robot that stands for the tested agent. In the hero they are cut out of one picture. Everywhere else they are modelled in code
- `scripts/site_data.py`, which takes one real change of the final test and gives it to the page. The tour, the runs, the mixes of edits, the verdict and the chat are all from that test
- Browser checks with Playwright at laptop and phone size, which also run on GitHub

**Why:** people understand a testing tool faster when every step has a face. The look follows a template that I liked, but only the style. The page about an honest testing tool can't show invented numbers, so the data comes from a script, and a test fails if the page and the published results no longer fit.

**How the hero moves:** the picture is cut into layers, like a paper theatre. The leaves are in front, so a helper can lean without showing that its feet are missing. The eyes are a layer of their own, and behind them the cloth is filled in, so they can blink.

**How the materials of the smaller pictures are made:** a small program calculates a little piece of knit, ribbed cloth, felt or leather as a picture of heights. It is repeated over each shape, and the light then falls on it as if it were real. The pictures for the rest of the page are taken from the same models.

**What the checks found:** the headline was cut off at widths around 1,024 pixels, and on short screens the guilty edit and the end of the verdict didn't fit. Both are fixed and tested.

**Interview questions**
1. **How do you make sure that the website shows real results?** No measured result is typed into the page. A script writes them into one file from the benchmark results, and a test compares that file with the results on every push.
2. **Why did you replace the 3D hero with flat layers?** The 3D version loaded a large library and still looked less real than the picture. The layers are about 320 KB, need no graphics card and work without JavaScript. The price is that the helpers can lean, but not turn. With reduced motion they stand still, and a test checks that.
3. **Is this your own design?** The style follows a Framer template, and I say so. The colours and the basic shapes of the characters follow it too. The hero is cut out of a picture, and I modelled the smaller characters in code from reference pictures. The texts, the code and the contents are made for Caveat. I didn't copy the template, because its licence is limited and its customers and prices would be false here.

## T17: The other four pages
**What was built**
- How it works: five cards that stack up, a chart about luck, and what Caveat can't do
- Playground: guess which of six edits broke an agent, then play back how Caveat found it. Every run can be opened step by step
- Benchmark: all 60 changes, the comparison with other methods, every miss with its reason, and the limits of the test
- Get started: five steps with commands to copy and what they really printed
- `scripts/first_run.py`, which follows Get started in a fresh clone, and `scripts/check_site.py`, which looks for invented numbers from the first design

**Why:** a site about honest testing has to pass the same kind of test. So the pages get their results from files, the commands are run before they are shown, and the weak points stand next to the score.

**What the checks found:** `pip install caveat` gives an old version that can't do what the page describes, so the page uses the repo. Some text on coloured cards was hard to read. On a phone, the Playground hid the old text of each edit, so nobody could have guessed.

**Interview questions**
1. **Why can't I mix the edits freely in the Playground?** Six edits can be mixed in 64 ways, and Caveat ran only 7 to 9 of them, because that was enough to find the guilty one. I could have calculated the rest, but then the page would show results that never happened.
2. **How do you know that the commands on the site work?** A script clones the repo from GitHub into an empty folder and runs the same list of commands that the page shows. It stops at the first one that fails. The page shows the output of that run, and a test fails if the two lists differ. It doesn't test the model download, because the models were already on my PC.
3. **Why do you show that simpler methods catch more breaks?** Because it's true, and people who compare tools would find it anyway. Those methods also block 7 to 17 of the 20 harmless changes. Caveat blocks none, but needs about six times as many runs. With both facts, readers can decide what matters to them.

## T18: API and database
**What was built**
- Four tables: users, upload tokens, projects and reports
- A small API that takes a report, gives it a long random link, and lets its owner list, hide and delete it
- Tests against a real Postgres, on this PC and on GitHub

**Why:** a shared report has to open for anyone with the link, but nobody else may change it. So the rules are in one place, the API, and the database is closed for everyone else. The tool itself needs none of this and still works offline.

**What the checks found:** stopping the local API in one certain way left the temporary database running. And I broke the safety code on purpose in six ways, for example by removing the check for the owner. The tests noticed every time.

**Interview questions**
1. **How do you make sure that one user can't touch another user's reports?** Every query that belongs to a user has the user's id in it, so a forgotten check afterwards can't leak anything. The tests let a second user try to read, list, change and delete a private report, on a real Postgres. The answer is always the same "not found" as for a link that doesn't exist.
2. **The API checks everything. Why Row Level Security as well?** Supabase also offers the tables directly over the web, with a public key. The API never sees those requests. With Row Level Security on and no rule that allows something, that way is closed. I also take away the rights of the public roles. The limit: the API's own database login is above these rules, so a mistake in the API is not caught by them.
3. **What happens if somebody uploads a script?** An upload must be JSON and fit the exact format of a report, so a web page is refused. A script inside a text, such as the agent's name, is kept as text. It is sent back as JSON with a header that forbids the browser to guess another type, and the viewer only ever shows it as text.

## T19: Login and tokens
**What was built**
- "Continue with GitHub", through Supabase. It asks for the profile and the email address only
- An Account page: create, name and remove upload tokens, sign out, and delete the account with everything in it
- The API's check of every login, and tests that try to get in with forged, expired and ended ones

**Why:** people should be able to manage their reports without a new password. The API can't just believe the website, because anybody can send it a request. So it checks every login itself.

**How a login is checked:** Supabase signs each login with a private key, like a seal. The API has the public key, which can check the seal but can't make one. The API also checks that the login is meant for this project and hasn't expired. Then it looks up in the database whether the session still exists.

**What the checks found:** a token name with half an emoji in it crashed the API, because the error message tried to send it back. Now the answer says what is wrong without repeating what was sent.

**Interview questions**
1. **Why isn't checking the signature enough?** A signed login stays valid until it expires, usually for an hour. Somebody who signs out or deletes the account expects it to end now. So the API also asks whether the session still exists. That costs one small database query for each private request.
2. **What is the difference between a login and an upload token?** A login belongs to a person in a browser, ends by itself and can manage everything of that person. An upload token belongs to a script, has no end date and can only upload. If it leaks, nobody can read or delete reports with it, and the owner can remove it. The database only has its hash, so a stolen database contains no usable tokens.
3. **How do you know that deleting an account leaves nothing behind?** Every row belongs to a user, and every user belongs to a login. The database itself deletes along this chain, in one step. A test fills two accounts, deletes one, and counts the rows in every table. It also checks that the old login and token no longer work.

## T20: Shareable reports
**What was built**
- `caveat login` saves an upload token without showing it
- `caveat share` removes secrets again, says what will be uploaded, asks, uploads and prints a link
- A page on the website that opens such a link without a login, with a clear message when something is in the way
- A sample report that is stored in the website, so it opens even when the server sleeps

**Why:** the person who has to approve a change often doesn't have Caveat. A link is enough for them. But a report contains parts of prompts and of what the agent did, so nothing may leave the PC without a look and a yes.

**What the checks found:** the secret filter didn't know Caveat's own upload tokens, so one in a prompt could have been shared. It does now. The headings of the report were also out of order for screen readers.

**Interview questions**
1. **How do you keep secrets out of a shared report?** They are removed when a run is saved, when the report is built and once more before the upload. The test plants seven kinds of secrets in a prompt, shares the report with a stand-in server and searches everything that arrived. The limit: a filter knows patterns, not meaning. A customer's name stays in, so the command says that and shows the file first.
2. **What happens when the free server is asleep?** It needs about a minute. The command and the page keep asking a harmless question until it answers, and say what they are waiting for. They tell a sleeping server from a paused database, because the second one doesn't fix itself in a minute.
3. **Someone uploads a report with a script in it. What does the reader see?** The script's text. The viewer never turns text into HTML, and a test opens such a report and checks that no image or script came out of it.

## T21: Dashboard
**What was built**
- A page with the user's projects. For each one: the pass rate of its last tests, the files that were blamed most often, and the history with filters for result and date
- Actions for each report: open, copy the link, make private, share again, delete
- Three steps for somebody who has no report yet, and clear messages while loading, when nothing matches and when something fails

**Why:** one report says what broke today. The history shows whether an agent gets worse, and which file is behind it again and again. It is also where the owner takes a report back.

**What the checks found:** messages at the top of the page were out of sight when a button further down was used, so they now float at the bottom.

**What the strict review found:** a helper process could do something real during a test, because the guard only watched the agent's own process. A report that claimed 30 million runs froze the reader's tab. And the pass rate could make the better agent look worse. All three are fixed, with tests that fail without the fix.

**Interview questions**
1. **How do you make sure that a user only sees their own projects?** The user's id comes from the checked login, never from the request, and is part of every query. Asking for somebody else's project gives the same empty answer as one that doesn't exist. Tests try it with a second user, and they fail if the check is taken out of a query.
2. **Why are the lists loaded in pages, and how is a row neither skipped nor shown twice?** So that the answer stays small. The rows are sorted by date and then by two more columns, because two reports can have the same date. Without that, the database may order them differently each time. A delete in another tab can still move a row, which is fine for 100 reports.
3. **The user clicks two filters quickly, and the first answer arrives last. What happens?** It is ignored. Every request knows whether the user has moved on, and a test delays the first answer on purpose.
4. **Why is the pass rate an average over the cases, not over all runs?** Caveat runs an unclear case up to 20 times and a clear one 5 times. Added up, a case that is right 40% of the time weighs four times as much as one that always fails, so the better agent gets the lower number.

## T22: GitHub check and LangGraph
**What was built**
- An action for GitHub that compares `caveat.lock` with the files of a pull request. It fails if something changed after the last test, or if that test wasn't a Pass. Its summary names the verdict and the guilty edit, and GitHub shows a note at the guilty line
- An adapter that connects a LangGraph agent to Caveat, and a small example with it

**Why:** a test only helps if nobody forgets it. GitHub has no graphics card for free, so it can't run the test again. But it can check that the test belongs to exactly this version of the files. And many agents are built with LangGraph, not in plain Python.

**What the checks found:** LangGraph starts several tool calls at the same time, which would mix up the recorded order. So the adapter insists on one after another. A wrong setup first counted as a crash of the agent, which could have become a false Block. Now it stops the test with an explanation.

**Interview questions**
1. **Can somebody cheat this check?** Yes. The test runs on the developer's PC, and the lock is a text file that anyone can edit. It catches the honest mistake: changing a prompt and forgetting to test it. Every summary says so. Stopping cheating would need a server with a graphics card that runs the test itself.
2. **Why does the action never run the agent?** It doesn't have to, and a pull request can come from a stranger. Comparing fingerprints of files is safe and takes seconds. It also uses the trigger that gives a stranger's pull request no secrets.
3. **How does the adapter work without changing the agent?** LangGraph agents get their model and tools from outside. The adapter hands in a model and tools that look the same but go through Caveat's session. In a test, the answers then come from the recording or a fake, and the real tools are never called.
