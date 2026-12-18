# AI-Based Resume Ranking & Candidate Filtering Platform

A Flask starter project for recruiters. It supports account registration/login, secure password hashing, resume upload (PDF/DOCX/TXT), skill extraction, transparent keyword-based match scoring, candidate filtering/sorting, recruiter plans, cart, demo checkout, and order history.

> **Important:** The current ranking engine is an explainable keyword/skill matcher, not a trained AI model. Treat scores as decision support only; review resumes manually and do not use protected characteristics or proxies in hiring decisions. Add validated ML/embedding models only after bias, privacy, and security testing.

## 1. Run locally

Requires Python 3.10+.

```bash
# Windows PowerShell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000 and register a recruiter account.

Linux/macOS:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

The SQLite database (`resume_platform.db`) and uploaded resumes (`uploads/`) are created automatically. Maximum upload size is 10 MB.

## 2. Included pages

- Register, login, logout
- Recruiter dashboard and candidate ranking
- Resume upload and candidate detail
- Product listing = recruiter subscription plans
- Cart, demo checkout, order confirmation, order history

The requested commerce flow is implemented as recruiter plan purchases. Checkout is **demo-only**; no payment provider is connected and no money is collected.

## 3. AWS deployment preparation

### EC2
1. Launch an Ubuntu EC2 instance and allow inbound TCP 80/443. For initial testing, SSH in and use a reverse proxy (Nginx) with Gunicorn.
2. Install Python, clone/copy this project, create a virtual environment, and install `requirements.txt`.
3. Set a strong `FLASK_SECRET_KEY` environment variable. Never use the development fallback in production.
4. Run with `gunicorn --workers 2 --bind 127.0.0.1:8000 app:app`; configure Nginx + HTTPS (Let's Encrypt).
5. Set `FLASK_DEBUG` off. Restrict SSH to your IP. Keep OS and dependencies patched.

### IAM
Attach an EC2 instance role (instance profile) rather than storing AWS access keys in code or `.env`. Grant only the minimum actions required for the resources you use. Example policy shape (replace region/account/resource names):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["sns:Publish"],
      "Resource": "arn:aws:sns:ap-south-1:ACCOUNT_ID:resume-alerts"
    },
    {
      "Effect": "Allow",
      "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query", "dynamodb:UpdateItem"],
      "Resource": [
        "arn:aws:dynamodb:ap-south-1:ACCOUNT_ID:table/ResumePlatformUsers",
        "arn:aws:dynamodb:ap-south-1:ACCOUNT_ID:table/ResumePlatformCandidates",
        "arn:aws:dynamodb:ap-south-1:ACCOUNT_ID:table/ResumePlatformOrders"
      ]
    }
  ]
}
```

Do not attach broad `AdministratorAccess` to the EC2 role.

### DynamoDB
The starter uses SQLite locally so it runs immediately. For a cloud deployment, create tables such as:
- `ResumePlatformUsers` (partition key: `user_id`)
- `ResumePlatformCandidates` (partition key: `candidate_id`; add a GSI on `user_id` and `score` for recruiter queries)
- `ResumePlatformOrders` (partition key: `order_id`; add a GSI on `user_id` and `created_at`)

Implement a repository layer using `boto3.resource("dynamodb")`, migrate existing records, and enable encryption at rest, point-in-time recovery, backups, and least-privilege IAM. Do not store raw resume text unless there is a clear retention need.

### SNS
Optional notifications are wired in `notify_new_candidate()`. Set:
```bash
AWS_REGION=ap-south-1
SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:ACCOUNT_ID:resume-alerts
```
The EC2 instance role must allow `sns:Publish`. Subscribe and confirm the recipient before expecting notifications.

## 4. Production hardening checklist

- Replace the development secret key; use HTTPS and secure cookie settings.
- Add CSRF protection, rate limiting, email verification, password reset, and audit logs.
- Store uploaded files in private S3 with encryption, malware scanning, access controls, and lifecycle retention.
- Add file type/content validation and protect against malicious documents.
- Use DynamoDB (or managed relational DB) rather than SQLite on multi-instance EC2.
- Add pagination, background processing (SQS/Celery), monitoring, backups, and alerting.
- Add consent, retention/deletion workflows, access controls, and privacy notice.
- Validate ranking quality and disparate impact before using scores in hiring. Keep human review in the loop.

## 5. Project structure

```text
ai_resume_platform/
├── app.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── upload.html
│   ├── candidate.html
│   ├── products.html
│   ├── cart.html
│   ├── checkout.html
│   ├── orders.html
│   └── order_detail.html
└── uploads/                 # created automatically
```
