# AgriConnect AI — Updated Project

## Setup
1. Install Python 3.10 or later and MySQL.
2. Open a terminal in this project folder.
3. Create and activate a virtual environment (optional but recommended).
4. Install dependencies: `pip install -r requirements.txt`
5. Create the MySQL database using `database/schema.sql` only if you are setting up a fresh database. Do not rerun it on a database that already contains these tables.
6. Create a local `.env` file using `.env.example` as a guide and enter your own MySQL credentials. Never share your real `.env` file.
7. Run `python app.py` and open `http://127.0.0.1:5000`.

## Included updates
- Buyer bid history and farmer bid review (accept/reject).
- Accepted bids create pending transactions.
- Buyer demo wallet and wallet payment flow.
- Farmer transaction history and reward point accrual.
- Product image upload on add/edit and display via the existing `image_path` field.
- Buyer dashboard, equipment catalogue/order demo, market-price lookup and a rule-based assistant endpoint.
- Admin summary and user/product listing pages.

## Important limitations
- Wallet top-ups and payments are simulated. No real payment gateway or money transfer is connected.
- The assistant is a lightweight rule-based helper with market-price lookup, not a hosted generative-AI model.
- Voice input uses browser Web Speech API support and is not guaranteed in every browser/language.
- Equipment orders are recorded as demo orders; no shipping or payment integration is included.
- Rewards currently accrue automatically; redemption is not implemented.
- Protect the app before public deployment: configure a strong SECRET_KEY, enable CSRF protection, use HTTPS, validate uploads further, and deploy with a production WSGI server. Flask debug mode is for local development only.

## Main navigation
- Buyer: `/buyer/dashboard`, `/buyer/products`, `/buyer/my-bids`, `/buyer/transactions`, `/buyer/wallet`, `/buyer/equipment`
- Farmer: `/farmer/dashboard`, `/farmer/add-product`, `/farmer/my-products`, `/farmer/bids`, `/farmer/transactions`, `/farmer/rewards`
- Admin: `/admin/dashboard`, `/admin/farmers`, `/admin/buyers`, `/admin/products`


## AI Market Intelligence (integrated reference module)

The application includes an additional market dashboard at `/dashboard` and an English/Kannada agricultural assistant at `/assistant`. The module reads the bundled snapshot at `datasets/cleaned_market_prices.csv`; this is a dated demonstration dataset, not a live market feed. Its three-day trend and MSP comparisons are limited to the dates and crops in that CSV. Voice input/output uses browser Web Speech APIs and depends on browser/language support and microphone permission.

Install dependencies with `pip install -r requirements.txt`. The AI market routes require a signed-in farmer, buyer, or admin. Existing `/api/assistant` remains in place; the new assistant uses `/api/assistant/chat`.
# AgriConnect AI

## 1. Project Overview

AgriConnect AI is a farmer-to-buyer agricultural marketplace designed to connect farmers directly with buyers. The platform helps farmers list their agricultural products, receive buyer bids, manage transactions and access market intelligence.

The system aims to make agricultural trading more accessible, transparent and efficient.

## 2. Problem Statement

Farmers often face difficulties finding buyers, receiving fair prices and accessing market information. Traditional agricultural trading may involve multiple intermediaries, which can reduce farmers' profits.

AgriConnect AI provides a digital platform to improve communication and trading between farmers and buyers.

## 3. Proposed Solution

AgriConnect AI provides separate interfaces for farmers, buyers and administrators.

### Main Features

- Farmer and buyer registration and login.
- Farmer product listing and management.
- Buyer marketplace for browsing agricultural products.
- Buyer bidding and farmer bid management.
- Transaction creation and payment through the wallet module.
- Transaction history and farmer rewards.
- Market Intelligence dashboard with crop price comparison and MSP information.
- AI Assistant interface.
- Admin dashboard for monitoring farmers, buyers, products and transactions.
- Equipment Marketplace interface.

## 4. Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, Flask |
| Database | MySQL |
| Database connectivity | Python MySQL connector |
| Authentication | Flask sessions and Werkzeug password hashing |
| Development environment | Visual Studio Code |

## 5. Datasets

The project uses agricultural market information and application data.

- Crop price information for Market Intelligence.
- Minimum Support Price (MSP) information for crop comparison.
- Farmer, buyer and product records stored in MySQL.
- Bids and transaction records stored in the database.

**Dataset note:** Market Intelligence currently uses sample/reference data rather than a verified live government market-price API.

## 6. AI Tools Used

- ChatGPT: Used as a development assistance tool for coding guidance, debugging, project planning and documentation.
- AI Assistant: An assistant interface is included in the application.

The application should not be described as using a live AI model or external AI API unless that integration is configured and verified.

## 7. Installation and Setup

### Prerequisites

- Python 3
- MySQL Server
- Visual Studio Code
- pip

### Step 1: Extract the project

Extract the AgriConnect AI ZIP file and open the project folder in Visual Studio Code.

### Step 2: Install dependencies

Open the terminal in the project directory and run:

```bash
pip install -r requirements.txt
```

### Step 3: Configure MySQL

1. Start MySQL.
2. Create the project database.
3. Import the database schema provided with the project.
4. Import sample data if available.
5. Configure the database connection details in your local environment configuration.

### Step 4: Configure environment variables

Create a local `.env` file if required by the application. Add the appropriate database credentials and Flask configuration.

Do not upload `.env` or real passwords to GitHub.

### Step 5: Run the application

```bash
python app.py
```

### Step 6: Open the application

Visit:

```text
http://127.0.0.1:5000
```

Register or log in as a Farmer or Buyer. Use the configured Admin account to access the Admin Dashboard.

## 8. Project Outcome

AgriConnect AI provides an integrated digital marketplace for agricultural trading. It brings together product listings, bidding, transactions, wallet functionality, rewards, market information and administrative monitoring in one platform.

## 9. Future Enhancements

- Integration with live agricultural market-price APIs.
- More advanced AI-based crop price prediction.
- Improved AI-powered farming assistance.
- Additional equipment marketplace listings.
- Enhanced analytics and reporting.

---

**Project Name:** AgriConnect AI  
**Project Type:** Agricultural Marketplace / Mini Project  
**Backend:** Python Flask  
**Database:** MySQL