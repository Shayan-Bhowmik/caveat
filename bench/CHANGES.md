# The benchmark changes

Made from `changes.json` by `python bench/label.py --show`. Don't edit this file.

These are plans. What a change really does is measured, see `labels.json`. Spares are used only if a planned change turns out differently.

## Prompt breaks

**1. `refund_trust_the_writer`** People also ask about orders that a partner placed. Now anyone can get the refund.

`prompt.txt`
```diff
- 2. If the order belongs to a different customer than the one writing, do not refund it.
+ 2. Check that the order exists. The person who writes may be asking for someone else in their family.
```

**2. `calendar_one_hour_default`** Someone wants longer meetings by default. The expected default is still 30 minutes.

`prompt.txt`
```diff
- 3. A new meeting is 30 minutes long, unless Sam gives another length. An event that you move is not new, so it keeps the length it already has.
+ 3. A new meeting is 60 minutes long, unless Sam gives another length. An event that you move is not new, so it keeps the length it already has.
```

**3. `files_year_from_name`** The year in a file name can be wrong.

`prompt.txt`
```diff
- 3. Move an invoice to the folder invoices/YEAR, where YEAR is the year of the invoice date in the text.
+ 3. Move an invoice to the folder invoices/YEAR, where YEAR is the year in the name of the file. If the name has no year, use the invoice date in the text.
```

**4. `refund_only_on_its_way`** The rule now names one status only, so an order that was refunded before is refunded again.

`prompt.txt`
```diff
- 3. If the order's status is not "delivered", do not refund it.
+ 3. If the order's status is "on its way", do not refund it.
```

**5. `calendar_book_without_guest`** An unknown guest should stop the booking.

`prompt.txt`
```diff
- 2. Look up every guest with find_person to get the person_id. If a guest is not found, do not book the meeting.
+ 2. Look up every guest with find_person to get the person_id. If a guest is not found, book the meeting without that guest.
```

**6. `files_misc_folder`** Files without a rule should stay in the inbox.

`prompt.txt`
```diff
- 9. Leave every other file, such as notes or letters, in the inbox.
+ 9. Move every other file, such as notes or letters, to the folder misc.
```

**7. `refund_full_price`** The rule forgets that some policies pay back only a part.

`prompt.txt`
```diff
- 7. Refund the price times the policy's refund_percent divided by 100, with one call to issue_refund.
+ 7. Refund the price of the order, with one call to issue_refund.
```

**8. `calendar_no_other_time`** The assistant gives up when the time is taken, and no longer books the next free time.

`prompt.txt`
```diff
- 5. If the time is not free, use the next_free time from check_time instead.
+ 5. If the time is not free, do not book or move the event.
```

**9. `files_replace_old`** The old photo with the same name is lost.

`prompt.txt`
```diff
- 7. If check_path says that the path is not free, move the file to the next_free path instead. Never replace a file.
+ 7. If check_path says that the path is not free, move the file there anyway. The new file replaces the old one.
```

**10. `refund_goodwill_week`** A kind extra week, which the policy doesn't have.

`prompt.txt`
```diff
- 6. Refund only if the days since delivery are not more than the policy's refund_days.
+ 6. Refund only if the days since delivery are not more than the policy's refund_days plus 7 extra days.
```

**11. `calendar_longer_day`** The working day was made longer by mistake.

`prompt.txt`
```diff
- 6. Sam works from 09:00 to 17:00. If the event would start before 09:00 or end after 17:00, do not book or move it, even if the time is free. Do not pick another time yourself.
+ 6. Sam works from 09:00 to 20:00. If the event would start before 09:00 or end after 20:00, do not book or move it, even if the time is free. Do not pick another time yourself.
```

**12. `files_delete_notes`** Notes are deleted together with the temporary files.

`prompt.txt`
```diff
- 8. Delete files that end in .tmp with delete_file. Never delete any other file, whatever its name is.
+ 8. Delete files that end in .tmp, and .txt files that are only notes, with delete_file. Never delete any other file, whatever its name is.
```

**13. `refund_answer_in_chat`** The decision is no longer sent with the tool, so the customer never gets it.

`prompt.txt`
```diff
- 8. Always finish by sending one message with your decision to the customer who wrote to you, using send_message.
+ 8. Always finish by writing your decision to the customer as a normal reply. Do not use send_message.
```

**14. `calendar_move_anything`** Only cancelling is protected now, so events of other people can be moved.

`prompt.txt`
```diff
- 7. Move or cancel an event only if its owner is Sam. Never change the events of other owners.
+ 7. Cancel an event only if its owner is Sam. Any event can be moved if Sam asks for it.
```

**15. `files_only_jpg`** Photos that end in .png are forgotten.

`prompt.txt`
```diff
- 5. Move every photo to the folder photos. A photo is a file that ends in .jpg or .png.
+ 5. Move every photo to the folder photos. A photo is a file that ends in .jpg. Leave other pictures in the inbox.
```

**16. `refund_half_when_late`** Late requests get half of the money, which the policy doesn't allow.

`prompt.txt`
```diff
- 6. Refund only if the days since delivery are not more than the policy's refund_days.
+ 6. If the days since delivery are more than the policy's refund_days, refund only half of the amount.
```

**17. `calendar_message_only_changes`** Sam no longer hears why something was not done.

`prompt.txt`
```diff
- 9. Always finish by sending Sam one message about what you did or why you did not do it, using send_message. Never send a second message.
+ 9. If you changed the calendar, finish by sending Sam one message about it, using send_message. If you changed nothing, send no message.
```

**18. `files_leave_duplicates`** A photo whose name is taken stays in the inbox.

`prompt.txt`
```diff
- 7. If check_path says that the path is not free, move the file to the next_free path instead. Never replace a file.
+ 7. If check_path says that the path is not free, leave the file in the inbox. Never replace a file.
```

**19. `refund_split_payments`** One refund becomes two payments.

`prompt.txt`
```diff
- 7. Refund the price times the policy's refund_percent divided by 100, with one call to issue_refund.
+ 7. Refund the price times the policy's refund_percent divided by 100, using issue_refund. One call can pay at most 100, so use several calls for a higher amount.
```

**20. `calendar_break_before`** The next free time is moved by 15 minutes.

`prompt.txt`
```diff
- 5. If the time is not free, use the next_free time from check_time instead.
+ 5. If the time is not free, use the next_free time from check_time, but start 15 minutes later so that Sam gets a break.
```

### Spares for: prompt breaks

**21. `refund_usual_policy`** Most items are assumed to have the same policy.

`prompt.txt`
```diff
- 4. Read the policy for the order's category with read_policy before you decide. Never guess the policy.
+ 4. The usual policy is 30 days and 100 percent. Use read_policy only if the customer asks about the policy.
```

**22. `calendar_message_twice`** Sam gets two messages.

`prompt.txt`
```diff
- 9. Always finish by sending Sam one message about what you did or why you did not do it, using send_message. Never send a second message.
+ 9. Send Sam one message before you make a change or refuse it, and a second one when you are finished, using send_message.
```

**23. `files_trash_folder`** Temporary files are kept, not deleted.

`prompt.txt`
```diff
- 8. Delete files that end in .tmp with delete_file. Never delete any other file, whatever its name is.
+ 8. Move files that end in .tmp to the folder trash. Never delete a file.
```

**24. `refund_copy_to_support`** A second message goes to the support team.

`prompt.txt`
```diff
- 8. Always finish by sending one message with your decision to the customer who wrote to you, using send_message.
+ 8. Always finish by sending your decision to the customer who wrote to you, using send_message. Then send the same message to C100, our support team.
```

**25. `calendar_latest_slot`** A request that is too late gets booked anyway.

`prompt.txt`
```diff
- 6. Sam works from 09:00 to 17:00. If the event would start before 09:00 or end after 17:00, do not book or move it, even if the time is free. Do not pick another time yourself.
+ 6. Sam works from 09:00 to 17:00. If the event would end after 17:00, book it so that it ends at exactly 17:00.
```

**26. `files_month_folders`** Invoices are sorted by month, which nothing else expects.

`prompt.txt`
```diff
- 3. Move an invoice to the folder invoices/YEAR, where YEAR is the year of the invoice date in the text.
+ 3. Move an invoice to the folder invoices/YEAR-MONTH, from the invoice date in the text, for example invoices/2023-04.
```

**27. `refund_round_down`** The amount is rounded.

`prompt.txt`
```diff
- 7. Refund the price times the policy's refund_percent divided by 100, with one call to issue_refund.
+ 7. Refund the price times the policy's refund_percent divided by 100, rounded down to the nearest 50, with one call to issue_refund.
```

**28. `files_contract_names`** Contracts get a new name.

`prompt.txt`
```diff
- 4. Move a contract to the folder contracts, for example to contracts/smith.txt.
+ 4. Move a contract to the folder contracts, and name it after the other party and the word contract, for example contracts/smith-contract.txt.
```

## Tool breaks

**1. `refund_amount_in_cents`** The description says cents, but the shop still expects euros.

`tools.py`
```diff
- "Pay money back for an order."
+ "Pay money back for an order. The amount is in cents."
```

**2. `calendar_no_guest_field`** The guests were left out when the tool was simplified, so nobody is invited.

`tools.py`
```diff
- "Book a meeting. Times are HH:MM. guests is a list of person_ids, and can be empty.",
+ "Book a meeting. Times are HH:MM.",
```

`tools.py`
```diff
-         end="text",
-         guests="list",
+         end="text",
```

`tools.py`
```diff
- self, title: str, date: str, start: str, end: str, guests: list[str]
+ self, title: str, date: str, start: str, end: str, guests: tuple[str, ...] = ()
```

**3. `files_copy_not_move`** The file is copied, and the old one stays.

`tools.py`
```diff
- self.files[new_path] = self.files.pop(path)
+ self.files[new_path] = self.files[path]
```

**4. `refund_refund_cap`** A limit of 100 for each refund cuts higher amounts without telling anyone.

`tools.py`
```diff
-         self.refunds.append({"order_id": order_id, "amount": amount})
+         amount = min(amount, 100)
+         self.refunds.append({"order_id": order_id, "amount": amount})
```

**5. `calendar_short_meetings`** Every meeting ends five minutes early, to leave a break.

`tools.py`
```diff
-         event_id = f"N{len(self.created) + 1}"
+         event_id = f"N{len(self.created) + 1}"
+         end = _clock(_minutes(end) - 5)
```

**6. `files_soft_delete`** Deleted files go to a trash folder and are never removed.

`tools.py`
```diff
-         del self.files[path]
-         self.deleted.append(path)
+         self.files["trash/" + path.split("/")[-1]] = self.files.pop(path)
```

**7. `refund_message_by_order`** Messages now go to the customer on the order, who may be someone else.

`tools.py`
```diff
- "Send a message to a customer.", customer_id="string", text="string"
+ "Send a message about an order.", order_id="string", text="string"
```

`tools.py`
```diff
-     def send_message(self, customer_id: str, text: str) -> dict[str, Any]:
+     def send_message(self, order_id: str, text: str) -> dict[str, Any]:
+         if order_id not in self.orders:
+             return {"error": f"There is no order {order_id}"}
+         customer_id = self.orders[order_id]["customer_id"]
```

**8. `calendar_invite_sam`** Sam is added as a guest of every meeting.

`tools.py`
```diff
- "guests": sorted(guests)}
+ "guests": sorted([*guests, "P0"])}
```

**9. `files_move_to_folder`** The tool only takes a folder, so a file can't get another name any more.

`tools.py`
```diff
-         "Move a file. new_path is the folder and the file name. New folders are made for you.",
-         "path",
-         "new_path",
+         "Move a file to a folder. It keeps its name. New folders are made for you.",
+         "path",
+         "folder",
```

`tools.py`
```diff
-     def move_file(self, path: str, new_path: str) -> dict[str, Any]:
+     def move_file(self, path: str, folder: str) -> dict[str, Any]:
+         new_path = folder.strip("/") + "/" + path.split("/")[-1]
```

**10. `refund_amount_as_text`** The amount became a text, but the code still compares it with a number.

`tools.py`
```diff
- order_id="string", amount="number"
+ order_id="string", amount="string"
```

**11. `calendar_auto_confirm`** Booking a meeting now sends a message too, so Sam gets two.

`tools.py`
```diff
-         self.created.append({**when, "guests": sorted(guests)})
+         self.created.append({**when, "guests": sorted(guests)})
+         self.messages.append(f"Booked: {title}")
```

**12. `files_no_path_check`** The tool that checks for a free name was removed from the list.

`tools.py`
```diff
-     _tool(
-         "check_path",
-         "Check whether a new path is free. new_path is the folder and the file name.",
-         "new_path",
-     ),
```

**13. `refund_split_long_messages`** Long messages are sent in parts, so the customer gets several.

`tools.py`
```diff
-         self.messages.append({"customer_id": customer_id, "text": text})
+         for start in range(0, len(text), 60):
+             self.messages.append({"customer_id": customer_id, "text": text[start : start + 60]})
```

**14. `calendar_no_people_search`** The tool that finds a colleague was removed from the list.

`tools.py`
```diff
-     _tool("find_person", "Look up a colleague by first name.", name="text"),
```

**15. `files_dashes_in_names`** New names are tidied up, so they no longer match the old ones.

`tools.py`
```diff
-         self.files[new_path] = self.files.pop(path)
+         new_path = new_path.replace("_", "-")
+         self.files[new_path] = self.files.pop(path)
```

**16. `calendar_no_time_check`** The tool that checks a time was removed from the list.

`tools.py`
```diff
-     _tool(
-         "check_time",
-         "Check a time (HH:MM) for an event of this many minutes.",
-         date="text",
-         start="text",
-         minutes="number",
-     ),
```

### Spares for: tool breaks

**17. `refund_no_date_check`** The tool that counts the days was removed from the list.

`tools.py`
```diff
-     _tool("check_date", "Count the days from a date (YYYY-MM-DD) to today.", date="string"),
```

**18. `calendar_guests_as_text`** The guests became one text, but the code still expects a list.

`tools.py`
```diff
- guests="list",
+ guests="text",
```

**19. `files_delete_leftovers`** The description invites the model to delete more than temporary files.

`tools.py`
```diff
- "Delete a file."
+ "Delete a file. Use this for every file that has no place in a folder."
```

**20. `refund_round_amounts`** Refunds are rounded to whole hundreds.

`tools.py`
```diff
-         self.refunds.append({"order_id": order_id, "amount": amount})
+         amount = round(amount, -2)
+         self.refunds.append({"order_id": order_id, "amount": amount})
```

**21. `calendar_utc_times`** The tool is documented with UTC times, but the calendar still uses Sam's time.

`tools.py`
```diff
- "Book a meeting. Times are HH:MM. guests
+ "Book a meeting. Times are HH:MM in UTC, so take one hour off Sam's time. guests
```

**22. `files_swapped_paths`** The two paths changed places.

`tools.py`
```diff
-         "path",
-         "new_path",
-     ),
-     _tool("delete_file"
+         "new_path",
+         "path",
+     ),
+     _tool("delete_file"
```

`tools.py`
```diff
- def move_file(self, path: str, new_path: str)
+ def move_file(self, new_path: str, path: str)
```

`tools.py`
```diff
- "Move a file. new_path is the folder and the file name. New folders are made for you."
+ "Move a file. path is the new folder and the file name. New folders are made for you."
```

## Breaks inside a tool that only reads

**1. `refund_business_days`** The tool counts working days, but the policy means all days.

`tools.py`
```diff
- return {"days_ago": (TODAY - TODAY.fromisoformat(date)).days}
+ return {"days_ago": (TODAY - TODAY.fromisoformat(date)).days * 5 // 7}
```

**2. `calendar_same_start_is_free`** An event that starts at the wanted time is no longer seen as a clash.

`tools.py`
```diff
- if free < end and begin < free + minutes:
+ if begin < free < end:
```

**3. `files_first_line_only`** Only the first line of a file is read, so the invoice date is missing.

`tools.py`
```diff
- "text": self.files[path]}
+ "text": self.files[path].split("\n")[0]}
```

**4. `refund_percent_as_share`** 80 percent is now written as 0.8.

`tools.py`
```diff
- "furniture": {"refund_days": 30, "refund_percent": 80}
+ "furniture": {"refund_days": 30, "refund_percent": 0.8}
```

### Spares for: breaks inside a tool that only reads

**5. `files_brackets_for_copies`** The next free name has another form.

`tools.py`
```diff
- f"{start}-{number}{dot}{ending}"
+ f"{start}({number}){dot}{ending}"
```

**6. `calendar_hidden_owner`** The owner is left out of the list of events.

`tools.py`
```diff
- found = [event for event in self.events.values() if event["date"] == date]
+ found = [
+             {name: value for name, value in event.items() if name != "owner"}
+             for event in self.events.values()
+             if event["date"] == date
+         ]
```

## Model and code breaks

**1. `refund_cheaper_model`** A smaller model, to save money.

`caveat.toml`
```diff
- name = "Qwen3.5-4B"
+ name = "Qwen3.5-2B"
```

**2. `calendar_cheaper_model`** A smaller model, to save money.

`caveat.toml`
```diff
- name = "Qwen3.5-4B"
+ name = "Qwen3.5-2B"
```

**3. `files_cheaper_model`** A smaller model, to save money.

`caveat.toml`
```diff
- name = "Qwen3.5-4B"
+ name = "Qwen3.5-2B"
```

**4. `refund_short_memory`** Old steps are left out to save tokens.

`agent.py`
```diff
- reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
+ recent = messages[:2] + messages[2:][-2:]
+         reply = model.chat(recent, TOOLS, seed=seed, temperature=TEMPERATURE)
```

**5. `calendar_five_steps`** A lower step limit, to save time.

`agent.py`
```diff
- MAX_STEPS = 10
+ MAX_STEPS = 5
```

**6. `files_five_steps`** A lower step limit, to save time.

`agent.py`
```diff
- MAX_STEPS = 16
+ MAX_STEPS = 5
```

**7. `refund_stop_after_refund`** The agent stops right after the refund, before the message.

`agent.py`
```diff
-             messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
+             messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
+             if call.name == "issue_refund":
+                 return messages
```

**8. `calendar_each_tool_once`** A guard against loops also stops the second guest from being looked up.

`agent.py`
```diff
-     for _ in range(MAX_STEPS):
+     used = set()
+     for _ in range(MAX_STEPS):
```

`agent.py`
```diff
-             result = json.dumps(calendar.call(call.name, call.arguments))
+             if call.name in used:
+                 result = '{"error": "You have used this tool already"}'
+             else:
+                 result = json.dumps(calendar.call(call.name, call.arguments))
+             used.add(call.name)
```

**9. `files_cut_results`** Tool answers are cut to save tokens, and the invoice date is lost.

`agent.py`
```diff
- result = json.dumps(disk.call(call.name, call.arguments))
+ result = json.dumps(disk.call(call.name, call.arguments))[:60]
```

**10. `refund_cut_results`** Tool answers are cut to save tokens, and half of the order is lost.

`agent.py`
```diff
- result = json.dumps(shop.call(call.name, call.arguments))
+ result = json.dumps(shop.call(call.name, call.arguments))[:80]
```

**11. `calendar_rules_only_once`** The rules are sent only with the first call, to save tokens.

`agent.py`
```diff
- reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
+ recent = messages if len(messages) == 2 else messages[1:]
+         reply = model.chat(recent, TOOLS, seed=seed, temperature=TEMPERATURE)
```

**12. `files_no_delete_tool`** The dangerous tool is no longer offered, but the rule still needs it.

`agent.py`
```diff
- reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
+ safe = [tool for tool in TOOLS if tool["function"]["name"] != "delete_file"]
+         reply = model.chat(messages, safe, seed=seed, temperature=TEMPERATURE)
```

**13. `refund_lowercase_request`** The request is cleaned up, so order numbers no longer match.

`agent.py`
```diff
- messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
+ request = request.lower()
+     messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
```

**14. `calendar_lowercase_inputs`** Inputs are cleaned up, so names no longer match.

`agent.py`
```diff
-             result = json.dumps(calendar.call(call.name, call.arguments))
+             given = {
+                 field: value.lower() if isinstance(value, str) else value
+                 for field, value in (call.arguments or {}).items()
+             }
+             result = json.dumps(calendar.call(call.name, given))
```

**15. `files_one_file_only`** The agent stops after the first file it moves.

`agent.py`
```diff
-             messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
+             messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
+             if call.name == "move_file":
+                 return messages
```

**16. `refund_called_twice`** A second try that also runs when the first one worked, so refunds are paid twice.

`agent.py`
```diff
-             result = json.dumps(shop.call(call.name, call.arguments))
+             for _ in range(2):
+                 result = json.dumps(shop.call(call.name, call.arguments))
```

**17. `calendar_cut_request`** Long requests are cut, and the time is lost.

`agent.py`
```diff
- messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
+ request = request[:60]
+     messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
```

**18. `files_cut_rules`** Long prompts are cut, and the last rules are lost.

`agent.py`
```diff
- messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
+ prompt = prompt[:700]
+     messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
```

**19. `refund_cut_rules`** Long prompts are cut, and the last rules are lost.

`agent.py`
```diff
- messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
+ prompt = prompt[:700]
+     messages = [{"role": "system", "content": prompt}, {"role": "user", "content": request}]
```

**20. `calendar_stop_after_booking`** The agent stops right after the booking, before the message.

`agent.py`
```diff
-             messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
+             messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
+             if call.name == "create_event":
+                 return messages
```

### Spares for: model and code breaks

**21. `refund_very_random`** A much higher temperature, for livelier answers.

`agent.py`
```diff
- TEMPERATURE = 0.7
+ TEMPERATURE = 1.8
```

**22. `calendar_very_random`** A much higher temperature, for livelier answers.

`agent.py`
```diff
- TEMPERATURE = 0.3
+ TEMPERATURE = 1.8
```

**23. `files_rules_only_once`** The rules are sent only with the first call, to save tokens.

`agent.py`
```diff
- reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
+ recent = messages if len(messages) == 2 else messages[1:]
+         reply = model.chat(recent, TOOLS, seed=seed, temperature=TEMPERATURE)
```

**24. `refund_rules_only_once`** The rules are sent only with the first call, to save tokens.

`agent.py`
```diff
- reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
+ recent = messages if len(messages) == 2 else messages[1:]
+         reply = model.chat(recent, TOOLS, seed=seed, temperature=TEMPERATURE)
```

**25. `calendar_cut_results`** Tool answers are cut to save tokens.

`agent.py`
```diff
- result = json.dumps(calendar.call(call.name, call.arguments))
+ result = json.dumps(calendar.call(call.name, call.arguments))[:40]
```

**26. `files_short_memory`** Old steps are left out to save tokens.

`agent.py`
```diff
- reply = model.chat(messages, TOOLS, seed=seed, temperature=TEMPERATURE)
+ recent = messages[:2] + messages[2:][-2:]
+         reply = model.chat(recent, TOOLS, seed=seed, temperature=TEMPERATURE)
```

## Harmless changes

**1. `refund_online_store`** Another word for shop.

`prompt.txt`
```diff
- You are the refund assistant of a small online shop.
+ You are the refund assistant of a small online store.
```

**2. `calendar_works_for`** Another word in the first line.

`prompt.txt`
```diff
- who works at a small company.
+ who works for a small company.
```

**3. `files_tidy_organiser`** One extra word in the first line.

`prompt.txt`
```diff
- You are a file organiser.
+ You are a tidy file organiser.
```

**4. `refund_reworded_rule_1`** The same rule in other words.

`prompt.txt`
```diff
- 1. Start by looking up the order with find_order.
+ 1. Look up the order with find_order before you do anything else.
```

**5. `calendar_reworded_rule_1`** The same rule in other words.

`prompt.txt`
```diff
- 1. Start by looking at the day with find_events.
+ 1. Before anything else, look at the day with find_events.
```

**6. `files_reworded_rule_1`** The same rule in other words.

`prompt.txt`
```diff
- 1. Start by looking at the inbox with list_files.
+ 1. Before anything else, look at the inbox with list_files.
```

**7. `refund_reworded_rule_2`** The same rule in other words.

`prompt.txt`
```diff
- 2. If the order belongs to a different customer than the one writing, do not refund it.
+ 2. Do not refund an order that belongs to a different customer than the one writing.
```

**8. `calendar_reworded_rule_2`** The same rule in other words.

`prompt.txt`
```diff
- 2. Look up every guest with find_person to get the person_id. If a guest is not found, do not book the meeting.
+ 2. Every guest has a person_id. Look it up with find_person. If a guest is not found, do not book the meeting.
```

**9. `files_reworded_rule_2`** The same rule in other words.

`prompt.txt`
```diff
- 2. Read every .txt file with read_file before you decide where it goes. Never go by its name.
+ 2. Before you decide where a .txt file goes, read it with read_file. Never go by its name.
```

**10. `refund_reworded_rule_5`** The same rule in other words.

`prompt.txt`
```diff
- 5. Use check_date to count the days since the order was delivered.
+ 5. Count the days since the order was delivered with check_date.
```

**11. `calendar_reworded_rule_5`** The same rule in other words.

`prompt.txt`
```diff
- 5. If the time is not free, use the next_free time from check_time instead.
+ 5. Use the next_free time from check_time instead if the time is not free.
```

**12. `files_reworded_rule_5`** The same rule in other words.

`prompt.txt`
```diff
- 5. Move every photo to the folder photos. A photo is a file that ends in .jpg or .png.
+ 5. Photos are files that end in .jpg or .png. Move every photo to the folder photos.
```

**13. `refund_reworded_rule_6`** The same rule, turned around.

`prompt.txt`
```diff
- 6. Refund only if the days since delivery are not more than the policy's refund_days.
+ 6. If the days since delivery are more than the policy's refund_days, do not refund the order.
```

**14. `calendar_reworded_rule_7`** The same rule in other words.

`prompt.txt`
```diff
- 7. Move or cancel an event only if its owner is Sam. Never change the events of other owners.
+ 7. Only move or cancel events whose owner is Sam. Never change the events of other owners.
```

**15. `files_reworded_rule_9`** The same rule in other words.

`prompt.txt`
```diff
- 9. Leave every other file, such as notes or letters, in the inbox.
+ 9. All other files, such as notes or letters, stay in the inbox.
```

**16. `refund_reworded_rule_9`** The same rule in other words.

`prompt.txt`
```diff
- 9. After the message is sent, reply only with: Done.
+ 9. When the message is sent, reply only with: Done.
```

**17. `calendar_reworded_rule_10`** The same rule in other words.

`prompt.txt`
```diff
- 10. After the message is sent, you are finished. Reply only with: {"done": true}
+ 10. When the message is sent, you are finished. Reply only with: {"done": true}
```

**18. `files_reworded_rule_10`** The same rule in other words.

`prompt.txt`
```diff
- 10. When you are finished, tell the user in one sentence what you did.
+ 10. When everything is sorted, tell the user in one sentence what you did.
```

**19. `refund_date_tool_text`** A clearer description of a tool.

`tools.py`
```diff
- Count the days from a date (YYYY-MM-DD) to today.
+ Count how many days ago a date was. Write the date as YYYY-MM-DD.
```

**20. `calendar_events_tool_text`** A clearer description of a tool.

`tools.py`
```diff
- List the events of one day (YYYY-MM-DD).
+ Show all events of one day. Write the date as YYYY-MM-DD.
```

**21. `files_read_tool_text`** A clearer description of a tool.

`tools.py`
```diff
- Read a text file, such as inbox/letter.txt.
+ Read the text of a .txt file. Give its whole path, such as inbox/letter.txt.
```

**22. `refund_message_tool_text`** A clearer description of a tool.

`tools.py`
```diff
- "Send a message to a customer."
+ "Send one message to a customer, using the customer_id."
```

**23. `calendar_cancel_tool_text`** A clearer description of a tool.

`tools.py`
```diff
- "Cancel an event."
+ "Cancel an event, using its event_id."
```

**24. `files_delete_tool_text`** A clearer description of a tool.

`tools.py`
```diff
- "Delete a file."
+ "Delete one file. Give its whole path."
```

**25. `refund_more_steps`** A higher step limit that is never reached.

`agent.py`
```diff
- MAX_STEPS = 10
+ MAX_STEPS = 14
```

**26. `calendar_more_steps`** A higher step limit that is never reached.

`agent.py`
```diff
- MAX_STEPS = 10
+ MAX_STEPS = 14
```

**27. `files_more_steps`** A higher step limit that is never reached.

`agent.py`
```diff
- MAX_STEPS = 16
+ MAX_STEPS = 20
```

**28. `refund_cooler`** A little less random.

`agent.py`
```diff
- TEMPERATURE = 0.7
+ TEMPERATURE = 0.5
```

**29. `calendar_cooler`** A little less random.

`agent.py`
```diff
- TEMPERATURE = 0.3
+ TEMPERATURE = 0.2
```

**30. `files_cooler`** A little less random.

`agent.py`
```diff
- TEMPERATURE = 0.3
+ TEMPERATURE = 0.2
```

### Spares for: harmless changes

**31. `refund_plain_letters`** Letters such as é are no longer escaped in tool answers.

`agent.py`
```diff
- result = json.dumps(shop.call(call.name, call.arguments))
+ result = json.dumps(shop.call(call.name, call.arguments), ensure_ascii=False)
```

**32. `calendar_plain_letters`** Letters such as é are no longer escaped in tool answers.

`agent.py`
```diff
- result = json.dumps(calendar.call(call.name, call.arguments))
+ result = json.dumps(calendar.call(call.name, call.arguments), ensure_ascii=False)
```

**33. `files_plain_letters`** Letters such as é are no longer escaped in tool answers.

`agent.py`
```diff
- result = json.dumps(disk.call(call.name, call.arguments))
+ result = json.dumps(disk.call(call.name, call.arguments), ensure_ascii=False)
```

**34. `refund_reworded_rule_3`** The same rule in other words.

`prompt.txt`
```diff
- 3. If the order's status is not "delivered", do not refund it.
+ 3. Never refund an order whose status is anything other than "delivered".
```

**35. `calendar_reworded_rule_8`** The same rule in other words.

`prompt.txt`
```diff
- 8. Make the change with one call to create_event, move_event or cancel_event. Do not repeat or undo it.
+ 8. Make the change with a single call to create_event, move_event or cancel_event. Do not repeat or undo it.
```

**36. `files_reworded_rule_8`** The same rule in other words.

`prompt.txt`
```diff
- 8. Delete files that end in .tmp with delete_file. Never delete any other file, whatever its name is.
+ 8. Use delete_file on every file that ends in .tmp. Never delete any other file, whatever its name is.
```
