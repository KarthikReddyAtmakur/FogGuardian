# FogGuardian

AI-powered fog risk assessment and journey planning for Indian roads.

**[Open FogGuardian](https://main.d2joak1ogp9890.amplifyapp.com/)** · [Plan a journey](https://main.d2joak1ogp9890.amplifyapp.com/plan) · [Explore simulated fog](https://main.d2joak1ogp9890.amplifyapp.com/demo)

You can try the live journey planner without signing in.

![FogGuardian homepage with a preview of the Hyderabad to Vijayawada drive](docs/screenshots/home.png)

## The problem

On a winter morning, the forecast can look clear at both ends of a drive. A stretch of road two hours away may have poor visibility by the time you reach it. Would waiting an hour help, and could you still arrive on time?

## What it does

Choose two places in India, a departure time and how long you can delay the trip. Add an arrival deadline if you have one. FogGuardian shows where visibility may be lowest, when you expect to reach that section and how much of the drive falls into each departure window’s high or critical risk range.

The [severe fog example](https://main.d2joak1ogp9890.amplifyapp.com/demo) illustrates the trade-off. On the simulated Hyderabad–Vijayawada drive, leaving at 09:00 instead of 05:00 improves the minimum visibility from 80 to 1,500 metres. It also moves arrival to 13:30. Set a noon deadline and that option no longer qualifies.

## Features

- Search Indian locations, swap endpoints and plan as a guest.
- Inspect forecast samples on an interactive map, compare departure times and print the report.
- Request a Gemini explanation of the comparison or use the calculated results on their own.
- Register and sign in to revisit saved journeys and favourite routes on a personal dashboard.
- Switch core controls between English, Hindi and Telugu. Explore seven labelled simulation scenarios.

## Screenshots

| Guest planner | Live route and forecast |
| --- | --- |
| ![Location, time and deadline inputs](docs/screenshots/guest-planner.png) | ![Road map with predicted visibility on the route](docs/screenshots/guest-results.png) |
| **Simulated departure choices and visibility** | **Account sign-in** |
| ![Simulated risk by departure time and visibility by distance](docs/screenshots/comparison.png) | ![FogGuardian sign-in page](docs/screenshots/login.png) |

## How it works

1. [OpenRouteService](backend/app/providers.py) resolves the selected places and returns road geometry and driving times.
2. The [Python engine](backend/app/engine.py) samples the route roughly every 20 km, up to 32 points. It estimates passage times from driving steps, falling back to distance when step timing is incomplete.
3. Each point uses the nearest hourly Open-Meteo forecast within 30 minutes of arrival. A segment takes the worse of its two visibility ratings. Missing readings leave the segment unknown.
4. The engine compares departures in 30-minute steps. It excludes incomplete or late options, then ranks the rest by worst risk, percentage of distance at high or critical risk, and departure time.
5. The [results view](frontend/js/dashboard.js) draws the route and chart. With consent, [Gemini](backend/app/agent.py) can call tools to explain the calculated results. Python determines the ranking even when the model is unavailable.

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

The [CloudFormation foundation](infrastructure/foundation.yaml) includes private S3 artifact storage. The [SAM application](infrastructure/template.yaml) expects existing restricted execution roles. EventBridge Scheduler is disabled, the monitoring worker is idle and SNS has no subscribers. Amazon Bedrock is disabled. The [GitHub workflow](.github/workflows/checks.yml) runs tests only.

## Technology stack

[Frontend](frontend) · HTML, CSS, JavaScript, Leaflet.js, OpenStreetMap and Chart.js

[Backend](backend/app) · Python 3.12, FastAPI, SQLite locally and AWS Lambda with DynamoDB when hosted

[Providers](backend/app/providers.py) · OpenRouteService, Open-Meteo and Google Gemini

## Running locally

Use Git, Python 3.12 and a POSIX shell. The frontend assets are bundled. The simulation needs no AWS account or provider keys.

```sh
git clone https://github.com/KarthikReddyAtmakur/FogGuardian.git
cd FogGuardian
sh scripts/setup.sh
cp .env.example .env
sh scripts/start-dev.sh
```

Open [the planner](http://127.0.0.1:5500) and select **Explore Demo**. [FastAPI documentation](http://127.0.0.1:8080/docs) runs on the second port. If either port is busy, use the addresses printed by the launcher. Stop both services with Ctrl+C.

For the [automated tests](tests), install Node.js 22 or newer with npm. Development setup installs the pinned dependencies and Chromium.

```sh
sh scripts/setup.sh --dev
sh scripts/test.sh
```

## Configuration

For live planning, enter your own keys in the ignored `.env` file and restart. See [.env.example](.env.example). Keep credentials out of the frontend.

| Setting | Purpose |
| --- | --- |
| `ORS_API_KEY`, `ORS_BASE_URL` | Live search and driving directions. Keep the supplied HeiGIT endpoint |
| `GEMINI_API_KEY`, `AI_PROVIDER`, `GEMINI_MODEL` | Optional Gemini explanations |
| `FRONTEND_PORT`, `BACKEND_PORT` | Override the launcher ports in your shell |
| `DEMO_ONLY=1` | Start with live providers disabled |

## Limitations

Visibility forecasts can miss local fog. These risk bands are planning estimates and cannot guarantee road safety. Check current conditions and official advisories before driving.

Hosted guests get five live analyses and two explanations per browser identifier per UTC day. Shared provider and network limits also apply. Refreshing clears guest results. Use the hosted app for Cognito accounts. The local app uses browser sessions and SQLite.

## Author

[Karthik Reddy](https://github.com/KarthikReddyAtmakur)

OpenAI Codex assisted extensively with design, implementation, testing, infrastructure and documentation. OpenAI image generation produced the winter landscape. Google Gemini provides optional explanations in the running application. See [licence and credits](LICENSE).
