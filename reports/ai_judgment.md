# AI judgment

AI did much of the building, so the checking mattered most.

**Where AI helped**

- GitHub Copilot wrote the cleaning, analysis and dashboard code from my prompts.
- Claude planned the steps, suggested prompts, computed reference figures and drafted the report.

**How I checked it**

- I compared Copilot's DuckDB results with figures Claude computed separately in pandas.
- I ran the scripts myself and reviewed the dashboard screen by screen.

**Where AI was wrong**

- **Scenario simulator (most serious).** The current setting used only the free-delivery group's orders. It showed Hyderabad at −₹156.74 per night order instead of −₹52.14. The code ran and Copilot's own tests passed. My prompt said "actual", which was ambiguous.
- **Question 6.** Copilot deducted refunds, giving −₹24.36 instead of −₹21.52 under the cost sheet formula.
- **Question 7.** Store cost was averaged across all cities, naming Gurugram instead of Hyderabad.

The lesson: code that runs is not evidence that the numbers are right.
