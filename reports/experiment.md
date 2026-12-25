# Experiment results since launch

All group outcomes use one row per assigned user; zero-order users remain in conversion, frequency, margin, and weekly-order analyses. AOV includes only users with at least one night order. Margins use the cost-sheet net revenue and are before night store cost.

## Balance checks

### Group split

| Group | Assigned users | Share (%) |
| --- | --- | --- |
| free_delivery | 21,098 | 50.23 |
| control | 20,902 | 49.77 |

**Result:** Chi-square=0.915, df=1, p=0.3389.

**Test:** Chi-square goodness-of-fit checks the observed group counts against a 50/50 split.

### Customer city

| Customer city | Free delivery | Control | Total |
| --- | --- | --- | --- |
| Bengaluru | 7,255 | 7,119 | 14,374 |
| Gurugram | 3,729 | 3,798 | 7,527 |
| Hyderabad | 3,727 | 3,731 | 7,458 |
| Mumbai | 6,387 | 6,254 | 12,641 |

**Result:** Chi-square=2.406, df=3, p=0.4925.

**Test:** Chi-square independence checks whether customer-city distribution differs between experiment groups.

### Pre-launch orders

| Measure | Free delivery mean | Control mean | Difference | 95% CI (difference) | Welch p-value |
| --- | --- | --- | --- | --- | --- |
| Pre-launch delivered orders per assigned user | 3.408 | 3.414 | -0.007 | [-0.065, 0.052] | 0.8257 |

- **Pre-launch delivered orders per assigned user:** Welch's t-test compares assigned-user values between groups without assuming equal variances.

## Since-launch outcomes

| Measure | Free delivery mean | Control mean | Difference | 95% CI (difference) | Welch p-value |
| --- | --- | --- | --- | --- | --- |
| Conversion (% with at least 1 night order) | 21.528 | 21.175 | 0.353 | [-0.431, 1.137] | 0.3773 |
| Night orders per assigned user | 0.747 | 0.650 | 0.097 | [0.067, 0.126] | 1.661e-10 |
| Mean night GMV per user with night orders (INR) | 473.893 | 474.338 | -0.445 | [-6.448, 5.558] | 0.8845 |
| Night margin per assigned user (INR) | 27.821 | 40.298 | -12.477 | [-14.155, -10.799] | 5.503e-48 |
| Total margin per assigned user (INR) | 364.371 | 371.836 | -7.465 | [-13.772, -1.158] | 0.02035 |

Conversion differences and confidence intervals are in percentage points; margin and GMV values are INR per user.

- **Conversion (% with at least 1 night order):** Welch's t-test compares assigned-user values between groups without assuming equal variances.
- **Night orders per assigned user:** Welch's t-test compares assigned-user values between groups without assuming equal variances.
- **Mean night GMV per user with night orders (INR):** Welch's t-test compares assigned-user values between groups without assuming equal variances.
- **Night margin per assigned user (INR):** Welch's t-test compares assigned-user values between groups without assuming equal variances.
- **Total margin per assigned user (INR):** Welch's t-test compares assigned-user values between groups without assuming equal variances.

## Weekly night orders per user

| Experiment week | Free delivery night orders / user | Control night orders / user | Lift (%) | 95% CI for lift |
| --- | --- | --- | --- | --- |
| 1 | 0.1084 | 0.0794 | 36.57 | [26.97%, 46.91%] |
| 2 | 0.1003 | 0.0789 | 27.19 | [18.22%, 36.84%] |
| 3 | 0.0954 | 0.0851 | 12.05 | [4.14%, 20.55%] |
| 4 | 0.0904 | 0.0790 | 14.42 | [6.23%, 23.24%] |
| 5 | 0.0883 | 0.0801 | 10.19 | [2.23%, 18.77%] |
| 6 | 0.0917 | 0.0815 | 12.51 | [4.51%, 21.12%] |
| 7 | 0.0880 | 0.0819 | 7.47 | [-0.36%, 15.91%] |
| 8 | 0.0842 | 0.0843 | -0.03 | [-7.22%, 7.72%] |

**Interval:** Weekly lift confidence intervals use a delta-method 95% CI for the free-delivery/control ratio of mean orders per user.

![Weekly night orders per assigned user](novelty.png)
