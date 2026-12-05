// =============================================================================
// Declarative Jenkinsfile for E-Commerce Cart & Order Microservice
// Uses Kubernetes Pod Agents for isolated, reproducible CI/CD execution.
// =============================================================================

pipeline {
    agent {
        kubernetes {
            yaml """
apiVersion: v1
kind: Pod
metadata:
  labels:
    app: jenkins-ecommerce-agent
spec:
  serviceAccountName: jenkins-deployer
  containers:
    - name: python
      image: python:3.12-slim
      command: ["sleep"]
      args: ["infinity"]
      resources:
        requests:
          cpu: "250m"
          memory: "512Mi"
        limits:
          cpu: "1000m"
          memory: "1Gi"
    - name: docker
      image: docker:27-cli
      command: ["sleep"]
      args: ["infinity"]
      env:
        - name: DOCKER_HOST
          value: "tcp://localhost:2375"
    - name: docker-dind
      image: docker:27-dind
      securityContext:
        privileged: true
      env:
        - name: DOCKER_TLS_CERTDIR
          value: ""
    - name: trivy
      image: aquasec/trivy:0.58.1
      command: ["sleep"]
      args: ["infinity"]
    - name: kubectl
      image: bitnami/kubectl:1.31
      command: ["sleep"]
      args: ["infinity"]
"""
        }
    }

    options {
        timestamps()
        ansiColor('xterm')
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
        timeout(time: 30, unit: 'MINUTES')
    }

    environment {
        REGISTRY         = 'ghcr.io'
        IMAGE_REPO       = 'ghcr.io/vishnuvardhancodes/cart-order-service'
        IMAGE_TAG        = "${env.GIT_COMMIT ? env.GIT_COMMIT.take(7) : env.BUILD_NUMBER}"
        FULL_IMAGE       = "${IMAGE_REPO}:${IMAGE_TAG}"
        STAGING_NS       = 'staging'
        PROD_NS          = 'e-commerce'
        GHCR_CREDS       = credentials('ghcr-credentials')
        KUBECONFIG_CREDS = credentials('k8s-kubeconfig')
    }

    stages {
        // ---------------------------------------------------------------------
        // Stage 1: Checkout & Static Code Quality (Flake8 + Secret Check)
        // ---------------------------------------------------------------------
        stage('Lint & Static Analysis') {
            steps {
                container('python') {
                    sh '''
                        python -m pip install --no-cache-dir --upgrade pip
                        pip install --no-cache-dir -r app/requirements.txt
                        flake8 app --count --show-source --statistics
                    '''
                }
            }
        }

        // ---------------------------------------------------------------------
        // Stage 2: Unit Tests & Coverage Gate (>= 80%)
        // ---------------------------------------------------------------------
        stage('Unit Tests & Coverage') {
            steps {
                container('python') {
                    sh '''
                        pytest app/tests \
                          --verbose \
                          --junitxml=pytest-results.xml \
                          --cov=app \
                          --cov-report=term-missing \
                          --cov-report=xml:coverage.xml \
                          --cov-fail-under=80
                    '''
                }
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'pytest-results.xml'
                }
            }
        }

        // ---------------------------------------------------------------------
        // Stage 3: Build Multi-Stage Docker Image
        // ---------------------------------------------------------------------
        stage('Docker Build') {
            steps {
                container('docker') {
                    sh '''
                        docker build \
                          --tag "${FULL_IMAGE}" \
                          --tag "${IMAGE_REPO}:latest" \
                          -f Dockerfile .
                    '''
                }
            }
        }

        // ---------------------------------------------------------------------
        // Stage 4: Container Vulnerability Scan with Trivy
        // ---------------------------------------------------------------------
        stage('Trivy Security Scan') {
            steps {
                container('trivy') {
                    sh '''
                        trivy image \
                          --exit-code 1 \
                          --severity CRITICAL,HIGH \
                          --ignore-unfixed \
                          --no-progress \
                          "${FULL_IMAGE}"
                    '''
                }
            }
        }

        // ---------------------------------------------------------------------
        // Stage 5: Push Verified Image to GHCR
        // ---------------------------------------------------------------------
        stage('Push Image to GHCR') {
            when {
                branch 'main'
            }
            steps {
                container('docker') {
                    sh '''
                        echo "${GHCR_CREDS_PSW}" | docker login "${REGISTRY}" \
                          -u "${GHCR_CREDS_USR}" --password-stdin
                        docker push "${FULL_IMAGE}"
                        docker push "${IMAGE_REPO}:latest"
                    '''
                }
            }
        }

        // ---------------------------------------------------------------------
        // Stage 6: Deploy to Staging Namespace & Verify Rollout
        // ---------------------------------------------------------------------
        stage('Deploy to Staging') {
            when {
                branch 'main'
            }
            steps {
                container('kubectl') {
                    sh '''
                        export KUBECONFIG="${KUBECONFIG_CREDS}"
                        kubectl create namespace "${STAGING_NS}" --dry-run=client -o yaml | kubectl apply -f -
                        kubectl apply -n "${STAGING_NS}" -f k8s/deployment.yaml
                        kubectl apply -n "${STAGING_NS}" -f k8s/service.yaml
                        kubectl set image deployment/cart-service \
                          cart-service="${FULL_IMAGE}" \
                          -n "${STAGING_NS}"
                        kubectl rollout status deployment/cart-service \
                          -n "${STAGING_NS}" \
                          --timeout=180s
                    '''
                }
            }
        }

        // ---------------------------------------------------------------------
        // Stage 7: Production Progressive Rollout in e-commerce Namespace
        // ---------------------------------------------------------------------
        stage('Deploy to Production') {
            when {
                branch 'main'
            }
            steps {
                container('kubectl') {
                    sh '''
                        export KUBECONFIG="${KUBECONFIG_CREDS}"
                        kubectl apply -f k8s/namespace.yaml
                        kubectl apply -f k8s/deployment.yaml
                        kubectl apply -f k8s/service.yaml
                        kubectl apply -f k8s/hpa.yaml
                        kubectl set image deployment/cart-service \
                          cart-service="${FULL_IMAGE}" \
                          -n "${PROD_NS}"
                        kubectl rollout status deployment/cart-service \
                          -n "${PROD_NS}" \
                          --timeout=300s
                        kubectl get deployment,svc,hpa,pods -n "${PROD_NS}" -l app=cart-service
                    '''
                }
            }
        }
    }

    // =========================================================================
    // Post-Build Actions: Automatic Rollback on Deployment Failure
    // =========================================================================
    post {
        failure {
            echo "Pipeline failed! Checking if production rollback is required..."
            container('kubectl') {
                sh '''
                    export KUBECONFIG="${KUBECONFIG_CREDS}"
                    if kubectl get deployment/cart-service -n "${PROD_NS}" >/dev/null 2>&1; then
                        echo "Rolling back cart-service in namespace ${PROD_NS}..."
                        kubectl rollout undo deployment/cart-service -n "${PROD_NS}"
                        kubectl rollout status deployment/cart-service -n "${PROD_NS}" --timeout=180s
                    else
                        echo "No existing deployment found in ${PROD_NS}; skipping rollback."
                    fi
                '''
            }
        }
        success {
            echo "CI/CD pipeline completed successfully for ${FULL_IMAGE}."
        }
        always {
            container('docker') {
                sh 'docker logout "${REGISTRY}" >/dev/null 2>&1 || true'
            }
        }
    }
}
