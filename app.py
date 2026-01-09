import urllib
from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, current_user, login_required
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func
from flask_login import logout_user
import requests
import time
from datetime import datetime, timedelta

app = Flask(__name__)
app.secret_key = "secret123"

# --- 1. SSMS CONNECTION SETTINGS ---
# IMPORTANT: Change 'YOUR_SERVER_NAME' to what you see when you open SSMS
server_name = 'LTIN588340' 
database_name = 'paper_trading_db'
sql_user = 'SA'  # Or your specific SQL username
sql_password = 'password-1'

params = urllib.parse.quote_plus(
    f'DRIVER={{ODBC Driver 17 for SQL Server}};'
    f'SERVER={server_name};'
    f'DATABASE={database_name};'
    f'UID={sql_user};'
    f'PWD={sql_password};'
    'Encrypt=yes;'
    'TrustServerCertificate=yes;'
)
app.config['SQLALCHEMY_DATABASE_URI'] = f"mssql+pyodbc:///?odbc_connect={params}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# --- 2. MODELS (Moved into app.py for simplicity) ---
from flask_login import UserMixin

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    balance = db.Column(db.Float, default=100000.0)

class Trade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    symbol = db.Column(db.String(10))
    quantity = db.Column(db.Integer)
    price = db.Column(db.Float)
    trade_type = db.Column(db.String(10))

# --- 3. LOGIN CONFIG ---
login_manager = LoginManager()
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- 4. STOCK HELPER ---
def get_price(symbol):
    """Get real-time price from Alpha Vantage (free tier)"""
    API_KEY = "5SC3PDL5F9QVR4WG"
    url = f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}&apikey={API_KEY}"
    
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        
        # Check for API rate limit message
        if 'Note' in data:
            print(f"API Rate limit: {data['Note']}")
            return 0.0
        
        # Check for error message
        if 'Error Message' in data:
            print(f"API Error: {data['Error Message']}")
            return 0.0
            
        # Extract price from Global Quote
        if 'Global Quote' in data and data['Global Quote']:
            price_str = data['Global Quote'].get('05. price', '0')
            if price_str and price_str != '0.0000':
                return float(price_str)
        
        print(f"No valid price data for {symbol}: {data}")
        return 0.0
        
    except Exception as e:
        print(f"Alpha Vantage Error for {symbol}: {e}")
        return 0.0


def get_historical_data(symbol):
    """Get historical daily prices from Alpha Vantage"""
    API_KEY = "5SC3PDL5F9QVR4WG"
    url = f"https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&symbol={symbol}&apikey={API_KEY}"
    
    try:
        response = requests.get(url, timeout=15)
        data = response.json()
        
        if 'Time Series (Daily)' in data:
            time_series = data['Time Series (Daily)']
            history = []
            
            # Get last 30 days of data
            for date, values in list(time_series.items())[:30]:
                history.append({
                    'date': date,
                    'open': float(values['1. open']),
                    'high': float(values['2. high']),
                    'low': float(values['3. low']),
                    'close': float(values['4. close']),
                    'volume': int(values['5. volume'])
                })
            
            return history
        else:
            print(f"Historical data error: {data}")
            return []
            
    except Exception as e:
        print(f"Alpha Vantage Historical Error: {e}")
        return []

# --- 5. ROUTES ---

@app.route('/')
def home():
    return redirect(url_for('login'))

@app.route('/stock/<symbol>')
@login_required
def stock_history(symbol):
    """Show historical prices for a stock"""
    history = get_historical_data(symbol.upper())
    current_price = get_price(symbol.upper())
    
    if not history:
        return f"Could not find historical data for {symbol.upper()}", 404
    
    return render_template('stock_detail.html', 
                         symbol=symbol.upper(), 
                         history=history,
                         current_price=current_price)


@app.route('/quote', methods=['POST'])
@login_required
def quote():
    symbol = request.form.get('symbol').upper()
    price = get_price(symbol)
    if price > 0:
        message = f"Current price for {symbol} is ₹{price:.2f}"
    else:
        message = "Symbol not found. Please try again (e.g., TSLA, GOOGL)."
    return render_template('dashboard.html', balance=current_user.balance, quote_message=message)

@app.route('/history')
@login_required
def history():
    # Fetch all trades for the current user from SSMS
    # .order_by(Trade.id.desc()) ensures the newest trades are at the top
    trades = Trade.query.filter_by(user_id=current_user.id).order_by(Trade.id.desc()).all()
    return render_template('history.html', trades=trades)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        # Check if username already exists
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            return render_template('register.html', error_message="Username already exists. Please choose a different username.")
        
        hashed_pw = generate_password_hash(password)
        new_user = User(username=username, password=hashed_pw)
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for('login'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password, request.form['password']):
            login_user(user)
            return redirect(url_for('dashboard'))
    return render_template('login.html')
@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', balance=current_user.balance)

@app.route('/buy', methods=['POST'])
@login_required
def buy():
    symbol = request.form['symbol'].upper()
    qty = int(request.form['quantity'])
    price = get_price(symbol) # Now returns 150.0
    
    cost = qty * price
    
    if current_user.balance >= cost:
        current_user.balance -= cost
        # Create the trade record
        trade = Trade(
            user_id=current_user.id, 
            symbol=symbol, 
            quantity=qty, 
            price=price, 
            trade_type="BUY"
        )
        db.session.add(trade)
        db.session.commit() # This saves it to SSMS
        return redirect(url_for('dashboard'))
    
    return "Insufficient Balance", 400

@app.route('/portfolio')
@login_required
def portfolio():
    # Query SSMS to get all unique stocks owned by the user
    # We sum the quantities: (Total Buy - Total Sell)
    holdings = db.session.query(
        Trade.symbol, 
        func.sum(Trade.quantity).label('total_qty')
    ).filter(Trade.user_id == current_user.id).group_by(Trade.symbol).all()
    
    # Only show stocks where the user still has shares (qty > 0)
    current_holdings = [h for h in holdings if h.total_qty > 0]
    
    return render_template('portfolio.html', holdings=current_holdings)

@app.route('/sell', methods=['POST'])
@login_required
def sell():
    symbol = request.form['symbol'].upper()
    qty_to_sell = int(request.form['quantity'])
    
    # Verify ownership in the database
    owned = db.session.query(func.sum(Trade.quantity)).filter(
        Trade.user_id == current_user.id, 
        Trade.symbol == symbol
    ).scalar() or 0

    if owned >= qty_to_sell:
        price = get_price(symbol)
        revenue = qty_to_sell * price
        
        # 1. Update User Balance in SSMS
        current_user.balance += revenue
        
        # 2. Record the Sell Trade (stored as a negative number to subtract from total)
        trade = Trade(
            user_id=current_user.id, 
            symbol=symbol, 
            quantity=-qty_to_sell, 
            price=price, 
            trade_type="SELL"
        )
        db.session.add(trade)
        db.session.commit()
        
    return redirect(url_for('portfolio'))
@app.route('/stock-search', methods=['GET', 'POST'])
@login_required
def stock_search():
    if request.method == 'POST':
        symbol = request.form.get('symbol').upper()
        return redirect(url_for('stock_history', symbol=symbol))
    return render_template('stock_search.html')

@app.route('/browse-stocks')
@login_required
def browse_stocks():
    # Comprehensive stock list from major exchanges
    all_stocks = [
        # US Tech Giants
        'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'NVDA', 'META', 'NFLX', 'AMD', 'INTC',
        'ORCL', 'CRM', 'ADBE', 'PYPL', 'UBER', 'LYFT', 'SNAP', 'TWTR', 'SPOT', 'ZM',
        # Financial
        'JPM', 'BAC', 'WFC', 'GS', 'MS', 'C', 'V', 'MA', 'AXP', 'COF', 'BRK-A', 'BRK-B',
        # Healthcare & Pharma
        'JNJ', 'PFE', 'UNH', 'ABBV', 'MRK', 'TMO', 'ABT', 'DHR', 'BMY', 'LLY', 'GILD', 'AMGN',
        # Energy
        'XOM', 'CVX', 'COP', 'SLB', 'EOG', 'PXD', 'MPC', 'VLO', 'PSX', 'HES', 'OXY', 'KMI',
        # Consumer & Retail
        'WMT', 'HD', 'PG', 'KO', 'PEP', 'MCD', 'NKE', 'SBUX', 'TGT', 'COST', 'LOW', 'TJX',
        # Industrial
        'BA', 'CAT', 'GE', 'MMM', 'HON', 'UPS', 'FDX', 'LMT', 'RTX', 'NOC', 'DE', 'EMR',
        # Media & Telecom
        'DIS', 'CMCSA', 'T', 'VZ', 'CHTR', 'TMUS', 'DISH', 'NWSA', 'FOX', 'PARA', 'WBD',
        # Automotive
        'F', 'GM', 'RIVN', 'LCID', 'NIO', 'XPEV', 'LI', 'RACE', 'TM', 'HMC',
        # Airlines & Travel
        'AAL', 'DAL', 'UAL', 'LUV', 'JBLU', 'ALK', 'SAVE', 'NCLH', 'CCL', 'RCL',
        # Real Estate & REITs
        'AMT', 'PLD', 'CCI', 'EQIX', 'PSA', 'EXR', 'AVB', 'EQR', 'MAA', 'ESS',
        # Utilities
        'NEE', 'DUK', 'SO', 'D', 'AEP', 'EXC', 'XEL', 'SRE', 'PEG', 'ED',
        # Materials & Mining
        'LIN', 'APD', 'ECL', 'FCX', 'NEM', 'GOLD', 'AA', 'X', 'CLF', 'NUE'
    ]
    
    stocks_with_prices = []
    for symbol in all_stocks[:50]:  # Limit to 50 to avoid API rate limits
        price = get_price(symbol)
        if price > 0:
            stocks_with_prices.append({'symbol': symbol, 'price': price})
    
    return render_template('browse_stocks.html', stocks=stocks_with_prices)

# --- 6. INITIALIZE TABLES AND RUN ---
if __name__ == "__main__":
    with app.app_context():
        # This creates the tables in SSMS automatically!
        db.create_all()
    app.run(debug=True)