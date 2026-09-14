# 🏠 Divar CRL - Real Estate Crawler

A Django-based web crawler system for scraping real estate listings from Divar.ir with multi-threaded processing and advanced data extraction capabilities.

## 🚀 project Starts

### 1. Prerequisites Installation

#### 📦 Required Services
- mongo
- redis
- fastapi
```bash
# build containers (mongo, redis, postgres, fastapi)
docker run -d --name mongo -p 27017:27017 -v mongo_data:/data/db --network fastapi-network mongo:7
docker run -d --name redis -p 6379:6379 -v redis_data:/data --network fastapi-network redis/redis-stack-server:latest
docker run -d \
  --name postgres \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=a13431343 \
  -e POSTGRES_DB=divar \
  -p 5432:5432 \
  -v postgres-divar-data:/var/lib/postgresql/data \
  --network fastapi-network \
  postgres:16
docker compose up --build -d     # this runs fastapi container in background. django should start manually

# resume containers
docker start mongo redis postgres
docker start fastapi_app      # or test fastapi manually: uvicorn main:app --host 0.0.0.0 --port 8001 --log-level debug --access-log --reload

# other comands
python manage.py crawl  # 🏃‍♂️ Start crawling (multi-threaded), recommended set socks5 proxy (http proxy not works)
python manage.py update  # 🔄 Update existing listings and mark expired
python manage.py runserver

# list of images
docker pull redis/redis-stack-server:latest
docker pull postgres:16
docker pull mongo:latest
docker pull docker.elastic.co/elasticsearch/elasticsearch:latest
```



#### 🍃 MongoDB Setup
```bash
mongo
> use admin
db.createUser({
    user: "akh",
    pwd: "a13431343",
    roles: [{ role: "readWrite", db: "divar" }]
})
```

### 2. Environment Configuration

Create `.env` file in project root:

```env
# 🧪 Testing Configuration
SECURE_SSL_REDIRECT=False  # Disable for local development

# 👤 Chrome Profile (optional)
CHROME_PROFILE_PATH=C:\\Users\\Admin\\AppData\\Local\\Google\\Chrome\\User Data
CHROME_PROFILE_FOLDER=Profile 7

# 🔑 Database Credentials
REDIS_PASS=
POSTGRES_DBNAME=divar
POSTGRES_USERNAME=postgres
POSTGRES_USERPASS=a13431343
MONGO_USER_NAME=akh
MONGO_USER_PASS=a13431343
MONGO_DBNAME=divar
MONGO_SOURCE=admin
MONGO_HOST=127.0.0.1

# 📁 File Paths
SCREENSHOT_IMAGE_PATH=media/file_{uid}/file_images
screenshot_map_path=media/file_{uid}/file_mapes
```

### 3. Core Configuration

Configure crawler settings in `divar_crl/settings.py`:

```python
# 🎯 Target Configuration (must be set together!)
FILES_URL = "https://divar.ir/s/tehran/buy-apartment"
CATEGORY = "apartment"  # Options: 'apartment', 'zamin_kolangy', 'vila'
IS_EJARE = False  # True for rental, False for sale

# 🧪 Testing
TEST_MANUAL_CARD_SELECTION = None  # or [(file_uid, file_url)] for specific testing
```


### Test Endpoints

Access test features via Django views:
- `http://localhost:8000/api/` - REST API endpoints for testing

## ⚙️ Configuration Details

### 🎯 Target Settings
All three settings must be configured together:

| Setting | Description | Example Values |
|---------|-------------|----------------|
| `FILES_URL` | Target URL for crawling | Different URLs for each category/type |
| `CATEGORY` | Property type | `apartment`, `zamin_kolangy`, `vila` |
| `IS_EJARE` | Rental vs Sale | `True` (rental), `False` (sale) |

**Example Auto-generation:**
```
Driver 1: /mnt/c/chrome/linux/chromedriver-linux64-1/chromedriver
Driver 2: /mnt/c/chrome/linux/chromedriver-linux64-2/chromedriver
Driver 3: /mnt/c/chrome/linux/chromedriver-linux64-3/chromedriver
```

### 🔍 Testing Specific Properties

For testing specific listings:
```python
# In settings.py
TEST_MANUAL_CARD_SELECTION = [
    ("abc123", "https://divar.ir/v/apartment-xyz"),
    ("def456", "https://divar.ir/v/villa-abc")
]
```

## 🏗️ Architecture Overview

### loggings
- **card logs**: file level loggins (like ❌ failes saved file..., ✅ saved files..) done after saving files in mongo in fastapi_app/methods


### ⚠️ Important Notes
- **FastAPI Root**: Don't change FastAPI directory structure - Django media paths are calculated relative to FastAPI location
- **Error Handling**: Errors are logged but don't re-raise to prevent double exceptions
- **Thread Safety**: Use Redis for driver coordination in multi-threaded environment
- **Proxy**: takes from os envirenmont (os.environ.get("HTTP_PROXY", ""))

### 📝 Logging
Centralized logging with separate files:
- `django.log`, `driver.log`, `redis.log`, `fastapi.log`, `cards.log`

## 🎯 Property Types Supported

| Type | Description | Special Features |
|------|-------------|------------------|
| 🏠 **Apartment** | Full residential units | Floor, elevator, parking details |
| 🏘️ **Vila** | Villa properties | Land area, different pricing structure |
| 🏞️ **ZaminKolangy** | Land/old houses | Simplified data model |

## 📋 Service Dependencies

- **MongoDB** (port 27017) - Required for data storage
- **Redis** (port 6379) - Required for task coordination  
- **FastAPI** (port 8001) - Required for file operations
- **PostgreSQL** (port 5432) - Optional additional database

## Redis
- **uid_url_list** table:
    data_key: in db like. title_url_list: 1) "Title 1|https://example.com/page1"
                                          2) "Title 2|https://example.com/page2"
- **unique_uid** table:
    used to track unique uids. is like: unique_uid: 1) "uid1" 2) "uid2"
    Important: `unique_uid` remains untouched, but `uid_url_list` popes by card crawler thread (after crawled)
- **data_stream** table: - Required for file operations
