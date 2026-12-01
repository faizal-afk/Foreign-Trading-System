# AI-Enabled Foreign Product Trading System
Flask + SQLite demonstration: browse international products with sample INR prices, get content-based recommendations, register/login, place demo orders, and review flagged transactions.

## AI product recommendations
TF-IDF vectorization + cosine similarity over product names, categories, descriptions and tags. This is content-based similarity, not deep learning.

## Fraud screening
An explainable rule-based demo checks:
- total >= ₹50,000: +40 points
- quantity >= 6: +25 points
- quantity >= 10: +15 points
- 3 or more previous orders by the account in the last 10 minutes: +30 points
A score >= 50 marks the order `Pending manual review`. Admin can approve/reject. This is NOT a trained ML model or bank-grade fraud detection.

## Run
python -m venv venv
Windows: venv\\Scripts\\activate
pip install -r requirements.txt
python app.py
Open http://127.0.0.1:5000

Register a user, then to make that user admin run in SQLite:
UPDATE users SET role='admin' WHERE email='your-email@example.com';

Limitations: INR prices are sample values; no live exchange rates, real payments, customs or shipping. Set a strong SECRET_KEY, disable debug mode and add CSRF/rate limiting before deployment.
