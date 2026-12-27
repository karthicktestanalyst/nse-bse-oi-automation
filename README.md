NSE & BSE F&O OI Automation – Workflow Documentation
1. Overview
The system automates daily End-of-Day (EOD) market data collection, analysis, report generation and Telegram delivery using GitHub Actions.

It operates independently in the cloud without requiring a personal computer to remain switched on.
2. Workflow Architecture
```mermaid
flowchart TD
    A[GitHub Actions Scheduler] --> B[Check Market Data Publication]
    B --> C{Required Files Available?}
    C -- No --> D[Wait for Next Scheduled Check]
    C -- Yes --> E[Download Official Exchange Data]
    E --> F[Validate Dates and Data Integrity]
    F --> G[Compare Previous Trading Session]
    G --> H[8-Point Noise Filter Engine]
    H --> I[Generate Trilingual Reports]
    I --> J[Validate Reports and Calculations]
    J --> K[Check Duplicate Delivery]
    K --> L[Telegram Bot Delivery]
    L --> M[Record Delivery Receipts]
    M --> N[Workflow Completed]
```
3. Automated Schedule
Time (IST)	Activity
7:45 PM	Initial publication check
8:15 PM	First retry
8:45 PM	Second retry
9:15 PM	Final scheduled check
The workflow runs every calendar day to accommodate regular trading sessions and special market openings. Closed market days are automatically skipped when no valid current-session reports are published.
4. Data Collection
The system collects and validates data from official exchange sources.
- NSE participant-wise Open Interest.
- NSE and BSE F&O Bhavcopy.
- FII derivatives statistics.
- FII and DII provisional cash flows.
- BSE participant-wise Open Interest.
- India VIX and GIFT Nifty.
- Trading holiday calendar.
Unavailable optional datasets are automatically skipped.
5. Market Analysis
The analytics engine compares the current trading session with the previous completed trading session.
Eight-Point Scoring Engine
Component	Maximum Weight
Index positioning	±2
Futures positioning	±1
Put-Call Ratio	±1
Cash market flows	±1
Stock derivatives	±1
Client positioning	±1
Bhavcopy confirmation	±1
Total	±8
Noise Filtering
- Expiry-day adjustments.
- Post-expiry adjustments.
- Futures rollover detection.
- Options directional efficiency.
- Monthly rollover monitoring.
- Low cash-flow filtering.
Additional Analytics
- Market directional bias.
- Institutional positioning.
- Max Pain.
- Potential support and resistance.
- Call and put writing activity.
- Aggregate stock derivatives analysis.
6. Report Generation
Reports are generated in three languages.
- English
- தமிழ் (Tamil)
- മലയാളം (Malayalam)
Deliverable	Description
Pre-Trade Report	15-page market analysis and summary
Calculation Guide	21-page beginner-friendly calculation methodology
Excel Calculator	11 interactive worksheets
Telegram Messages	12 formatted trilingual messages
7. Telegram Delivery
After successful validation, the Telegram bot automatically delivers the following items.
Sequence	Content
1–4	English messages
5–8	Tamil messages
9–12	Malayalam messages
13	Pre-Trade PDF
14	Calculation Guide PDF
15	Excel Calculator
Each successful delivery is recorded using its Telegram message ID.
8. Error Handling and Recovery
- Prevents previous-session reports from being resent.
- Rejects incorrectly dated exchange files.
- Skips unavailable optional datasets.
- Prevents duplicate delivery of confirmed items.
- Supports recovery from interrupted deliveries.
- Stops automatic retries when delivery confirmation is uncertain.
- Maintains workflow execution logs and report archives.
9. Security Architecture
Security Control	Status
GitHub Actions Secrets	Enabled
Secret scanning	Enabled
Push protection	Enabled
Main branch protection	Enabled
Mandatory security checks	Enabled
CODEOWNERS approval	Enabled
Force push restrictions	Enabled
Branch deletion protection	Enabled
Administrator bypass	Enabled
Sensitive Telegram credentials are managed through GitHub Actions Secrets.
10. Development and Deployment Workflow
```mermaid
flowchart TD
    A[Code Changes] --> B[Pull Request]
    B --> C[Automated Security Scan]
    C --> D{Checks Passed?}
    D -- No --> E[Fix Issues]
    E --> B
    D -- Yes --> F[Repository Owner Review]
    F --> G[Merge into Main]
    G --> H[Updated Production Automation]
```
External contributions require successful security checks and repository owner approval. The administrator retains bypass privileges.
11. Monitoring and Maintenance
The repository provides manual workflow options for maintenance and verification.
- Draft: Generate reports without Telegram delivery.
- Historical Test: Validate calculations and report generation against historical data.
- Check Bot: Verify Telegram connectivity and destination without posting.
12. Project Information
Property	Details
Version	v1.0.0
Hosting	GitHub Actions
Repository	Public
Execution	Fully automated
Time zone	IST
Delivery	Telegram Bot
Languages	English, Tamil, Malayalam
Production status	Enabled
- GitHub Repository
- Workflow Dashboard
- Security Dashboard
13. Future Enhancements — v1.1.0
- Individual stock F&O analysis.
- Stock-wise Max Pain and PCR.
- Stock buildup and unwinding detection.
- Unusual OI and volume screening.
- Bullish and bearish stock rankings.
- Breakout and breakdown watchlists.
- Dedicated stock screener PDF and Excel calculator.
Disclaimer: This project is intended for educational and market research purposes only. Market analysis and generated signals do not constitute financial advice or guarantee future market performance.
