# Knight Capital Trading Software Deployment (Banking and Fintech case study)
Category: Case Study - Banking and Fintech
Outcome: Failure
Country: United States
Period: 2012
Arabic keywords: نايت كابيتال، خطأ نشر البرمجيات، التداول الآلي، إدارة الإصدارات، الخسارة في دقائق

## Summary
On 1 August 2012 the trading firm Knight Capital lost about 440 million dollars in 45 minutes because of a faulty software deployment. The firm had to be rescued and was later sold.

## What happened
New code was installed by hand on eight servers, but one server was missed. A reused setting activated old, unused code on that server, which sent millions of unintended orders. Automated warning emails before the market opened were not acted on, and there was no quick way to stop the system.

## Why it failed
- Manual deployment without verification
- Dead code left in production
- Reuse of an old configuration flag
- No kill switch
- Alerts not monitored

## Lessons for project managers
- Automate deployment and verify every server
- Remove unused code
- Have a tested kill switch for automated systems
- Treat alerts as part of the process
- Review deployments with a second person

Note: dates and figures are approximate and come from public reporting; verify them before quoting.
