# Ariane 5 Flight 501 (Aerospace and Defense case study)
Category: Case Study - Aerospace and Defense
Outcome: Failure
Country: France
Period: 1996
Arabic keywords: أريان 5، إعادة استخدام البرمجيات، خطأ برمجي، اختبار النظام، افتراضات التصميم

## Summary
The first Ariane 5 rocket veered off course and destroyed itself about 37 seconds after launch in June 1996, with four satellites on board.

## What happened
Guidance software was reused from Ariane 4. A number conversion overflowed because Ariane 5 flew a faster trajectory, and both the main and backup units, running identical software, shut down. The function that failed was not even needed after lift-off, and the software had not been tested with Ariane 5 flight data.

## Why it failed
- Software reused without checking its assumptions
- No test with realistic trajectory data
- Identical backup offered no protection against a design error
- Unneeded code left running

## Lessons for project managers
- Reused components must be re-validated in the new context
- Test with realistic operational data
- Redundancy does not protect against common design faults
- Remove or disable functions that are not needed

Note: dates and figures are approximate and come from public reporting; verify them before quoting.
