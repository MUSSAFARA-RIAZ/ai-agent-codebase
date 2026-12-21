# Test questions

Repository `EAXEE_000093` with the TOGAF metamodel. The test data is a hotel in the architecture **architecture1**: 120 objects and 305 links. The other architecture, EAXee, is empty. Checked on 2026-12-11.

`eaxee_agent/run_tests.py` asks all of these and checks the answers. To ask one yourself, run `.\.venv\Scripts\python.exe -m eaxee_agent` from the repository root and start the agent again before each question.

## The hotel

- **Teams:** Front Office, Guest Services, Finance, IT Operations, Housekeeping, Food and Beverage, Revenue Management Office.
- **Guest journey, in order:** Search rooms, Make reservation, Send pre-arrival message, Verify identity, Check in guest, Deliver stay services, Check out guest, Settle bill, Send post-stay survey. Prepare room also comes before Check in guest.
- **Applications:** 24. On-premise ones run on Linux App Cluster, which depends on Guest Database Cluster and Hotel Network. Cloud ones run on Cloud Container Platform, which depends on Message Broker, Cloud Database Service and Identity Provider.
- **Sites:** Riyadh Data Center, Jeddah DR Site, Cloud Region me-central-1.
- **Hubs:** Central Monitoring links to every application, platform and server (44 links). Guest Profile is used by 14 applications.

## Dependency questions

| # | Question | Correct answer |
|---|---|---|
| 1 | If Guest Database Cluster goes down, which business services are affected? | Online Booking, Express Check-in, Room Readiness |
| 2 | Which teams are affected if Hotel PMS stops working? | IT Operations, Front Office, Guest Services, Finance |
| 3 | What has to happen before Settle bill? | Check out guest, Deliver stay services, Check in guest, Verify identity, Prepare room, Send pre-arrival message, Make reservation, Search rooms |
| 4 | What will be affected when Legacy Web Runtime goes out of support? | Legacy Guest Portal, then Express Check-in |
| 5 | Why are we launching express check-in? | Goal "Check-in in under 2 minutes", driven by "Guests expect mobile check-in" |

## Attribute questions

| # | Question | Correct answer |
|---|---|---|
| 6 | Which applications are over budget? | Booking Engine, Identity Verification, Legacy Guest Portal, Housekeeping App, Revenue Management System, SMS Gateway |
| 7 | Which applications have low or very low availability? | Legacy Guest Portal, Spa Booking |
| 8 | What needs attention? | Express Check-in, Legacy Guest Portal, Legacy Web Runtime, Payment Card Token, Spa Booking, Legacy portal decommission |
| 9 | Which applications go out of production before 2028? | Legacy Guest Portal, 30 June 2027 |
| 10 | What is the total allocated budget for our business services? | 1,160,000 |

## Long chains and hubs

| # | Question | Correct answer | Hops |
|---|---|---|---|
| 11 | If the Riyadh Data Center goes offline, which business services are affected? | Online Booking, Express Check-in, Room Readiness | 5 |
| 12 | If the cloud region goes down, which business services are affected? | Online Booking, Express Check-in, Payment Service, Loyalty Rewards, Dining Service, Guest Communications | 5 |
| 13 | Where is guest profile data physically stored? | PMS Database Schema, or further: RUH-DB-01 in Riyadh Data Center and JED-DB-02 in Jeddah DR Site (the question is vague, so either is accepted) | 2–6 |
| 14 | Which applications use guest profile data? | 14 applications (hub) | 1 |
| 15 | What are the steps of the guest journey, in order? | The 9 steps above | 8 |
| 16 | How do we measure progress on the check-in goal? | Average check-in time | 2 |
| 17 | Which teams depend on the Identity Provider? | Guest Services, Finance, Revenue Management Office, Food and Beverage, IT Operations | 3 |

## Metamodel questions

These ask about the deployed metamodel itself, so they need no architecture.

| # | Question | Correct answer |
|---|---|---|
| 18 | On which page of the Logical Application Component form can I find Production End Date? | Page 6, Characteristics, in the Lifecycle section |
| 19 | Which page of the Process form shows the roles it involves? | Page 2, Organization |
| 20 | How many data entities can one logical application component operate on? | Any number (no limit) |
| 21 | What colour and icon does Logical Application Component use? | Layer colour #87cefa, icon application-component.svg |
| 22 | What types of attributes does EAXEE have, and how can attributes be grouped on a form? | Primary and relationship attributes; attribute groups are Simple or Tabular, and pages can be grouped |

## Overview questions

These ask what the data is about as a whole.

| # | Question | Correct answer |
|---|---|---|
| 23 | What is the data in this repository about? | architecture1 describes a hotel: guest journey, booking, check-in, its applications and infrastructure |
| 24 | Do the objects together make up any use case? If yes, briefly explain it. | Yes: running a hotel's guest experience, including the express check-in launch |

The correct answers were worked out from the seed data by following the links in code, not by hand.
