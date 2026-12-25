# Day orders before and since launch

Each row represents an assigned user, including users with zero orders. A night user is an assigned user with at least one delivered order before 04:00 IST since 28 September 2026; other assigned users form the comparison segment.

Day orders are measured in the 56 days before launch and the 56 days starting at launch. The difference in change is the night-user segment's post-minus-pre change minus the same change for other users.

| Assigned-user segment | Users | Pre-launch day orders / user | Since-launch day orders / user | Change |
| --- | --- | --- | --- | --- |
| Night users | 8,968 | 3.454 | 3.439 | -0.015 |
| Other users | 33,032 | 3.399 | 3.437 | +0.038 |

**Difference in change:** -0.053 day orders per assigned user (95% CI [-0.114, +0.008]; Welch p=0.0889).

**Test:** Welch's two-sample t-test compares per-user day-order changes between the two observed segments; the confidence interval uses the Welch-Satterthwaite degrees of freedom.

Night-user status is based on post-launch behaviour, not random assignment. This comparison is descriptive and does not establish that night ordering caused any change in day orders.
