# E-Commerce Cart & Order Microservice (`cart-order-service`)

Production-ready DevOps reference repository demonstrating an end-to-end **FastAPI** microservice containerized with a hardened multi-stage **Docker** build, orchestrated on **Kubernetes**, and automated with **GitHub Actions** and **Jenkins** CI/CD pipelines.

---

## Repository Architecture

```text
.
├── .github/
│   └── workflows/
│       └── ecommerce-cd.yml   # GitHub Actions: Gitleaks, Flake8, SonarQube, Pytest, Trivy, GHCR, Staging & Prod K8s
├── app/
│   ├── __init__.py
│   ├── main.py                # FastAPI microservice (/healthz, /api/v1/cart/{user_id}, /api/v1/cart/add)
│   ├── requirements.txt       # App, testing, coverage, and linting dependencies
│   └── tests/
│       ├── __init__.py
│       └── test_cart.py       # Pytest unit & integration tests (>85% coverage)
├── k8s/
│   ├── namespace.yaml         # 'e-commerce' Kubernetes namespace
│   ├── deployment.yaml        # 3-replica Deployment, RollingUpdate, resource limits, probes, UID 1001 securityContext
│   ├── service.yaml           # ClusterIP Service mapping port 80 -> 8080
│   └── hpa.yaml               # autoscaling/v2 HPA (3 to 50 pods @ 70% CPU)
├── .dockerignore              # Excludes VCS, caches, virtualenvs, and test artifacts from build context
├── .gitignore                 # Standard Python/DevOps git exclusions
├── Dockerfile                 # Multi-stage python:3.12-slim non-root (UID 1001) container
├── Jenkinsfile                # Declarative Jenkins pipeline with K8s pod agents, Trivy & auto-rollback
└── README.md                  # Architecture, local run, Kubernetes & CI/CD guide
```

### Architecture Flow

```text
Developer Push (GitHub: VishnuVardhanCodes)
   │
   ▼
[Stage 1-2: Security & Lint]  Gitleaks Secret Scan ──► Flake8 Lint ──► SonarQube
   │
   ▼
[Stage 3: Test Gate]          Pytest + Coverage (--cov-fail-under=80)
   │
   ▼
[Stage 4: Build & Scan]       Multi-stage Docker Build ──► Trivy (CRITICAL/HIGH) ──► Push to ghcr.io
   │
   ▼
[Stage 5: Staging]            Deploy to K8s `staging` namespace ──► kubectl rollout status
   │
   ▼
[Stage 6-7: Production]       Deploy to K8s `e-commerce` namespace (Argo Rollouts / RollingUpdate)
                                └── On Failure: Automatic Rollback (`kubectl rollout undo`)
```

---

## 1. Local Development & Testing

### Prerequisites
- Python 3.12+
- Docker Desktop / Docker Engine (optional, for container runs)
- `kubectl` & Kubernetes cluster (Kind, Minikube, EKS, GKE, or AKS)

### Run Locally with Python

```bash
# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Linux/macOS
# .venv\Scripts\Activate.ps1     # Windows PowerShell

# Install dependencies
pip install -r app/requirements.txt

# Run Flake8 linting
flake8 app --count --show-source --statistics

# Run Pytest with coverage verification
pytest app/tests --verbose --cov=app --cov-report=term-missing --cov-fail-under=80

# Start the FastAPI server
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

### API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Liveness & readiness probe returning service health status |
| `GET` | `/api/v1/cart/{user_id}` | Fetch current cart items, subtotal, tax (`8%`), and grand total |
| `POST` | `/api/v1/cart/add` | Add or increment an item in the user's cart and recalculate totals |

Example request:

```bash
curl -X POST http://localhost:8080/api/v1/cart/add \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "user-101",
    "item_id": "sku-keyboard",
    "name": "Mechanical Keyboard",
    "unit_price": 120.00,
    "quantity": 2
  }'
```

---

## 2. Docker Build & Run

The `Dockerfile` uses a **two-stage build** on `python:3.12-slim` and executes as a hardened non-root user (`appuser`, UID `1001`) on port `8080`.

```bash
# Build the production image
docker build -t ghcr.io/vishnuvardhancodes/cart-order-service:1.0.0 .

# Run the container locally
docker run -d --name cart-service -p 8080:8080 \
  ghcr.io/vishnuvardhancodes/cart-order-service:1.0.0

# Verify health endpoint and non-root user
curl http://localhost:8080/healthz
docker exec cart-service id
```

---

## 3. Kubernetes Deployment

Apply the manifests in order to provision the `e-commerce` namespace, `Deployment`, `ClusterIP` `Service`, and `HorizontalPodAutoscaler`:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml
kubectl apply -f k8s/hpa.yaml

# Monitor rollout and verify resources
kubectl rollout status deployment/cart-service -n e-commerce
kubectl get all,hpa -n e-commerce
```

### Key Kubernetes Highlights
- **Zero-Downtime Updates:** `RollingUpdate` with `maxSurge: 25%` and `maxUnavailable: 10%`.
- **Resource Governance:** CPU (`100m` request / `500m` limit) and Memory (`128Mi` request / `512Mi` limit).
- **Autoscaling:** `autoscaling/v2` HPA scales between `3` and `50` replicas at `70%` average CPU utilization.
- **Security Hardening:** Pod & container `securityContext` enforces `runAsNonRoot: true`, `runAsUser: 1001`, `allowPrivilegeEscalation: false`, and drops all Linux capabilities.

---

## 4. CI/CD Pipelines

### GitHub Actions (`.github/workflows/ecommerce-cd.yml`)
Configure the following repository secrets in **GitHub Settings → Secrets and variables → Actions** before running on `main`:
- `KUBE_CONFIG`: Base64/raw kubeconfig for staging and production Kubernetes clusters.
- `SONAR_TOKEN` & `SONAR_HOST_URL` *(optional)*: Enables the SonarQube static analysis step.
- `GITHUB_TOKEN`: Automatically provided by GitHub Actions for Gitleaks and pushing images to `ghcr.io`.

### Jenkins (`Jenkinsfile`)
Configure the following credentials in Jenkins **Manage Jenkins → Credentials**:
- `ghcr-credentials` (Username with password / GitHub PAT with `write:packages`).
- `k8s-kubeconfig` (Secret file containing cluster `kubeconfig`).

The Jenkins pipeline runs on dynamic **Kubernetes pod agents** (`python:3.12-slim`, `docker:27-cli`, `docker:27-dind`, `aquasec/trivy`, `bitnami/kubectl`) and includes a `post { failure { ... } }` block that automatically executes `kubectl rollout undo` if production deployment fails.

---

## 5. Pushing to GitHub (`VishnuVardhanCodes`)

```bash
git init
git add .
git commit -m "feat: add end-to-end e-commerce microservice with Docker, K8s, and CI/CD"
git branch -M main
git remote add origin https://github.com/VishnuVardhanCodes/ecommerce-devops-assignment.git
git push -u origin main
```
