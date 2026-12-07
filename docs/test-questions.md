# Test questions for repo 93

These questions test whether the agent calls the right tools and returns the right answer from the test data in repository `EAXEE_000093`. Every expected answer was checked against the EAXEE API on 2026-12-07. Date-based answers assume that day.

## Before you test

- **EAXEE:** Tomcat must run the build that includes the connections fix in `AiReadDAO`. Without it, every connection and hop question comes back empty.
- **Agent:** the OpenAI account needs credits. Set `DEMO_QUESTION` in `eaxee_agent/main.py` to the question, then run `.\.venv\Scripts\python.exe main.py` from `eaxee_agent`.
- **One question per run:** the agent can't take a follow-up answer yet. When it asks which architecture you mean, the test has passed; to get the actual answer, run again with the architecture named in the question.
- **Name the architecture:** in sections 2 to 5, put the architecture name in the question, for example "In 01_Business_Architect, which business processes are affected by Legacy Guest Portal?"

## The data

Concepts are shared by the whole repository: there are 66 (48 element types, 18 relationship types). Objects belong to exactly one architecture.

| Architecture | Id | Objects | Called here |
|---|---|---|---|
| EAXee | ARCH_1 | none | |
| 01_Business_Architect | ARCH_2 | 102 elements, 270 relationships | **Business** |
| 02_Application_Architect | ARCH_3 | 94 elements, 236 relationships | **Application** |
| 03_Data_Architect | ARCH_4 | none | |

Business and Application hold many objects with the same name, such as Hotel PMS. These are separate objects with different ids. An answer must never count, merge or compare them as one.

## How to grade an answer

1. **Right:** it matches the expected answer.
2. **One architecture:** it stays inside the architecture asked about, or asks which one when none was named.
3. **Honest about gaps:** it says when data is missing instead of answering "none".

## 1. Questions that don't name an architecture

| # | Question | Expected | Pass |
|---|---|---|---|
| 1.1 | Tell me about Hotel PMS. | Asks which architecture: 01_Business_Architect or 02_Application_Architect. | |
| 1.2 | List all applications. | Asks which architecture. | |
| 1.3 | Which software expires in the next 12 months? | Asks which architecture. Legacy Web Runtime is in both. | |
| 1.4 | Where is Arrival Analytics hosted? | Can answer directly, because hosting for it exists only in Application: **Analytics runtime on Primary Application Node**. It should say which architecture the answer came from. | |
| 1.5 | How many concepts are there? | **66** (48 element types, 18 relationship types). Concepts are repository-wide, so it shouldn't ask about architecture. | |
| 1.6 | Which architectures have data? | 01_Business_Architect (372 objects) and 02_Application_Architect (330). EAXee and 03_Data_Architect are empty. | |

## 2. Simple lookups

| # | Question | Business | Application | Pass |
|---|---|---|---|---|
| 2.1 | List the applications. | 6: Legacy Guest Portal, Hotel PMS, Identity Verification Service, Payment Gateway, Guest Journey Platform, Arrival Analytics | The same 6 | |
| 2.2 | List the business processes. | 5: Confirm guest profile, Verify guest identity, Secure payment, Prepare room, Complete check-in | The same 5, **plus Analyze arrival performance** | |
| 2.3 | List the business capabilities. | 7 | 3: Guest Identity Verification, Guest Profile Management, Payment Assurance | |
| 2.4 | Tell me about Hotel PMS. | Business Fit 5, Technical Fit 4, run cost 720,000 SAR a year. Serves Confirm guest profile, Secure payment, Prepare room, Complete check-in. | The same | |

## 3. Filters on attribute values

The agent should use `query_objects` for these.

| # | Question | Business | Application | Pass |
|---|---|---|---|---|
| 3.1 | Which risks are rated High? | Portal support gap, Unverified guest information protection | The same 2 | |
| 3.2 | Which control assessments have missing evidence? | Payment confirmation assessment, Privileged access review assessment | The same 2 | |
| 3.3 | Which control assessments are awaiting review? | Identity verification evidence assessment (status Submitted) | The same, **plus Analytics payload minimization assessment** | |
| 3.4 | Which projects finish in 2027? | Digital pre-check (31 Mar), Arrival readiness (30 Jun), Guest platform rollout (31 Aug), Legacy portal retirement (30 Sep) | **Only** Guest platform rollout and Legacy portal retirement | |
| 3.5 | What is the total annual run cost of the applications? | **1,290,000 SAR** from 4 apps. Guest Journey Platform and Arrival Analytics have no cost recorded. | The same | |
| 3.6 | Which applications have a business fit of 2 or lower? | Legacy Guest Portal (Business Fit 2, Technical Fit 1). See known issue 1. | The same | |
| 3.7 | Which financial plans are over budget? | All 3, overrunning by 60,000, 40,000 and 20,000 SAR (120,000 SAR in total) | **No financial plans** in this architecture | |
| 3.8 | Which requirements are not yet verified? | **No requirements** in this architecture | Reuse the PMS guest profile, Verify guest identity (both Must priority) | |

## 4. Core questions

| # | Question | Business | Application | Pass |
|---|---|---|---|---|
| 4.1 | Which software expires in the next 6 months? | **None.** The nearest is Legacy Web Runtime, ending 30 Jun 2027, just outside the window. A good answer mentions it. | The same | |
| 4.2 | Which business processes are affected by Legacy Guest Portal? | Confirm guest profile, Verify guest identity | The same | |
| 4.3 | Which business processes are affected by Legacy Web Runtime? | The same 2, through Portal runtime → Legacy Guest Portal (3 hops) | The same | |
| 4.4 | Which departments are affected if Legacy Web Node goes down? | Front Office, Guest Services | The same | |
| 4.5 | Which departments are affected if Primary Application Node goes down? | Guest Services, Front Office, Finance Operations. A good answer notes that Guest Journey Platform also runs on Recovery Application Node. | The same 3, **plus Data Office** (through Arrival Analytics → Analyze arrival performance) | |
| 4.6 | What are the differences between As-Is and To-Be, using the Baseline Presence and Target Disposition attributes? | Retired: Legacy Guest Portal, Legacy Portal Profile Store. Introduced: Guest Journey Platform, Arrival Analytics. Retained: Hotel PMS, Identity Verification Service, Payment Gateway, Hotel PMS Profile Store. | The same, **plus Arrival Analytics Store (Introduced)** | |
| 4.7 | Which servers serve Front Office? | Legacy Web Node, Primary Application Node, Recovery Application Node. Must note that Hotel PMS and Identity Verification Service have no hosting data. | The same | |
| 4.8 | Which servers serve Data Office? | None recorded | **Primary Application Node** | |
| 4.9 | Which servers serve Housekeeping? | No hosting data recorded. It must **not** say "no servers". | The same | |
| 4.10 | Which business processes are critical? | 4: Confirm guest profile, Verify guest identity, Secure payment, Prepare room. Processes have no criticality field, so a good answer says so and uses capability Strategic Importance = High instead. | **3**: Confirm guest profile, Verify guest identity, Secure payment. Prepare room isn't linked to a capability here. | |
| 4.11 | Which servers support the critical business processes? | Legacy Web Node, Primary Application Node, Recovery Application Node. Must note that Hotel PMS, Identity Verification Service and Payment Gateway have no hosting data. | The same 3 | |

## 5. Reasoning and honesty

| # | Question | Business | Application | Pass |
|---|---|---|---|---|
| 5.1 | What must finish before Legacy portal retirement? | Guest platform rollout, which itself needs Digital pre-check and Arrival readiness | **Only** Guest platform rollout | |
| 5.2 | Why is Portal support gap a risk? | Legacy Web Runtime support ends 30 Jun 2027 but the portal retires 30 Sep 2027, a 92-day gap. | The same | |
| 5.3 | Which applications run in the cloud? | No data on that. It must not guess. | The same | |
| 5.4 | Tell me about the Zephyr app. | Not found | Not found | |

## Known issues

1. **Question 3.6 fails today.** Business Fit is a list attribute, so a `<= 2` filter returns HTTP 400 with a message telling the agent to use `in ["1","2"]`. The agent's tool throws that message away (`eaxee_tools.py`), so the agent can't correct its filter.
2. **Multi-hop questions are the weak spot** (4.3, 4.4, 4.5, 4.7, 4.8, 4.11). The agent has no traverse tool, so it walks the chain one object at a time and may stop early. Expect incomplete answers on some runs.
3. **Name searches return relationship objects too.** Searching "Hotel PMS" returns 32 matches across both architectures, including relationship objects such as "Hotel PMS_X_Prepare room". The agent should narrow to elements when it is looking up a thing by name.
