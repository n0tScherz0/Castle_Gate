# Deployment Guide — Railway

## Before Deploying

### 1. Generate Secure Keys (DONE ✓)
- `SECRET_KEY` has been generated in `.env`

### 2. Add PostgreSQL on Railway
1. Go to your Railway dashboard
2. Click **"+ New"** → **Add PostgreSQL**
3. Copy the auto-generated `DATABASE_URL` from the PostgreSQL plugin
4. Add it to your Backend service environment variables

### 3. Set Environment Variables on Railway

In your Backend service, add these variables:

```
SECRET_KEY = EoKn7oFuF9g7l9fO4q3kHIBQwBYLvVHTsqIPflsVYzYh3VMZ0YqOiyhluFhpq7zSNshXAW6PZkrCXv4uYW_3eg
DATABASE_URL = postgresql://... (from PostgreSQL plugin)
FRONTEND_URL = https://<your-frontend-domain>.up.railway.app
BACKEND_URL = https://<your-backend-domain>.up.railway.app
```

### 4. Optional — Reddit API Credentials
If you want live Reddit scraping:
```
REDDIT_CLIENT_ID = <from https://www.reddit.com/prefs/apps>
REDDIT_CLIENT_SECRET = <from https://www.reddit.com/prefs/apps>
REDDIT_USER_AGENT = AntiGravity/1.0 by <YourUsername>
REDDIT_USERNAME = <your-reddit-username>
REDDIT_PASSWORD = <your-reddit-password>
```

Without these, the app runs in **mock mode**.

## Deployment Steps

### Step 1: Commit Your Changes
```bash
git add .env README.md
git commit -m "Deployment ready: secure SECRET_KEY and environment configuration"
git push
```

### Step 2: Configure Railway Variables
1. Open Railway dashboard
2. Click your Backend service
3. Go to **Variables** tab
4. Add all required variables from Step 3 above
5. Railway auto-deploys on variable changes

### Step 3: Monitor Deployment
1. Go to **Deployments** tab
2. Watch the build/deployment logs
3. Check for `✅ Database tables initialised.` in logs

### Step 4: Verify Health
- Visit `https://<your-backend>.up.railway.app/health`
- Should return `200 OK`

## Troubleshooting

### Database Connection Fails
- ✅ Verify `DATABASE_URL` is set in Railway (not empty)
- ✅ Ensure PostgreSQL plugin is active

### CORS Errors
- ✅ Check `FRONTEND_URL` matches your frontend domain
- ✅ Restart the service after updating variables

### Health Check Fails
- ✅ Check the deployment logs for specific errors
- ✅ Ensure all required dependencies installed (check Procfile)

## What's Configured

✅ **Procfile** — Correct uvicorn start command
✅ **nixpacks.toml** — Python 3.10, dependencies, start command
✅ **railway.json** — Health check, restart policy configured
✅ **Code** — Auto-creates tables, handles env variables
✅ **Dependencies** — All included in requirements.txt
✅ **Security** — Secure SECRET_KEY generated

Your deployment is now **READY** ✓
