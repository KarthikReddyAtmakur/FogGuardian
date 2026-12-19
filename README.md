# FogGuardian

Check where fog could affect a drive in India and compare departure times without signing in.

**[Open FogGuardian](https://main.d2joak1ogp9890.amplifyapp.com/)** · [Plan a journey](https://main.d2joak1ogp9890.amplifyapp.com/plan) · [Explore simulated fog](https://main.d2joak1ogp9890.amplifyapp.com/demo)

![FogGuardian homepage with a preview of the Hyderabad to Vijayawada drive](docs/screenshots/home.png)

## Plan a journey

A highway can be foggy even when both cities are clear. Enter your starting point, destination and departure time in IST. Choose how long you can delay the trip and set an arrival deadline if needed.

The map and chart show where visibility may drop and when you’ll reach each stretch. **Exposure** is the percentage of the route rated high or critical risk.

In the [Hyderabad–Vijayawada simulation](https://main.d2joak1ogp9890.amplifyapp.com/demo), delaying departure from 05:00 to 09:00 improves minimum visibility from 80 to 1,500 metres. But arriving at 13:30 would mean missing a noon deadline.

Forecasts can miss local fog, so even a low risk rating cannot guarantee a safe drive. Check current conditions and official advisories before setting out.

You can print any report. Sign in before planning to save journeys and favourite routes on your dashboard. Core controls support English, Hindi and Telugu. Seven labelled scenarios are available in Demo Mode.

**Guest limits** apply per browser. You can request up to five live analyses and two AI explanations each day. Limits reset at midnight UTC (05:30 IST). Shared network and provider quotas also apply. Refreshing clears guest results.

## Screenshots

| Guest planner | Live route and forecast |
| --- | --- |
| ![Location, time and deadline inputs](docs/screenshots/guest-planner.png) | ![Road map with predicted visibility on the route](docs/screenshots/guest-results.png) |
| **Simulated departure choices and visibility** | **Account sign-in** |
| ![Simulated risk by departure time and visibility by distance](docs/screenshots/comparison.png) | ![FogGuardian sign-in page](docs/screenshots/login.png) |

## How it works

1. [OpenRouteService](backend/app/providers.py) supplies the route and driving times. The [Python engine](backend/app/engine.py) estimates arrival at roughly 20 km intervals, capped at 32 points.
2. Each point uses the nearest hourly Open-Meteo forecast within 30 minutes of arrival. A segment takes the worse of its endpoint ratings. Missing data leaves it unclassified.
3. Python compares departure times in 30-minute steps, excluding incomplete forecasts and late arrivals. It prioritises lower peak risk, then lower exposure, then earlier departure.
4. The [results page](frontend/js/dashboard.js) works without AI. With consent, [Google Gemini](backend/app/agent.py) can explain how the options compare.

## AWS architecture

![Hosted request flow, member authentication, storage and disabled monitoring worker](docs/architecture.svg)

| Service | Role |
| --- | --- |
| AWS Amplify Hosting | Serves the static frontend over HTTPS |
| Amazon API Gateway | Routes guest requests and validates tokens on private endpoints |
| AWS Lambda | Runs FastAPI, route analysis and the optional assistant |
| Amazon DynamoDB | Stores member journeys, preferences, favourites and usage counters |
| Amazon Cognito | Handles registration, sign-in and verified-email recovery |
| AWS Secrets Manager | Keeps provider keys on the backend |
| Amazon CloudWatch | Collects operational logs and metrics |

[CloudFormation](infrastructure/foundation.yaml) provisions private S3 artifact storage. The [SAM template](infrastructure/template.yaml) uses existing restricted roles. EventBridge Scheduler and Amazon Bedrock are disabled. SNS has no subscribers. [GitHub Actions](.github/workflows/checks.yml) runs tests only.

## Running locally

The [frontend](frontend) uses HTML, CSS, JavaScript, Leaflet, OpenStreetMap and Chart.js. The [FastAPI backend](backend/app) uses browser sessions and SQLite locally. Cognito accounts are available on the hosted site.

Use Git, Python 3.12 and a POSIX shell. Demo Mode needs no AWS account or provider keys.

```sh
git clone https://github.com/KarthikReddyAtmakur/FogGuardian.git
cd FogGuardian
sh scripts/setup.sh
cp .env.example .env
sh scripts/start-dev.sh
```

Open [the local site](http://127.0.0.1:5500) and choose **Explore Demo**. [FastAPI docs](http://127.0.0.1:8080/docs) run on port 8080. If either port is busy, the launcher prints alternative addresses. Press Ctrl+C to stop both services.

### Configuration

For live planning, add your keys to the ignored `.env` file and restart. See [.env.example](.env.example) for defaults.

| Setting | Purpose |
| --- | --- |
| `ORS_API_KEY`, `ORS_BASE_URL` | Live search and directions. Keep the supplied HeiGIT endpoint. |
| `GEMINI_API_KEY`, `AI_PROVIDER`, `GEMINI_MODEL` | Enable optional Gemini explanations. |
| `FRONTEND_PORT`, `BACKEND_PORT` | Set these in your shell to change the preferred ports. |
| `DEMO_ONLY=1` | Disable live providers. |

### Tests

The [test suite](tests) requires Node.js 22+ and npm. Development setup installs Chromium.

```sh
sh scripts/setup.sh --dev
sh scripts/test.sh
```

## Author

[Karthik Reddy](https://github.com/KarthikReddyAtmakur)

OpenAI Codex assisted extensively with design, implementation, testing, infrastructure and documentation. OpenAI image generation produced the winter landscape. See [licence and credits](LICENSE).
