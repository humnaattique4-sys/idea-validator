pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '30'))
    }

    parameters {
        booleanParam(
            name: 'NIGHTLY',
            defaultValue: false,
            description: 'Run the full retrieval evaluation and compare it with the stored baseline.'
        )
        string(
            name: 'REGISTRY',
            defaultValue: 'localhost:5000',
            description: 'Registry that receives the tagged images.'
        )
    }

    environment {
        TAG = ''
        NAMESPACE = 'idea-validator'
        GATEWAY_IMAGE = 'idea-validator/gateway'
        UI_IMAGE = 'idea-validator/ui'
    }

    stages {
        stage('Checkout') {
            steps {
                script {
                    checkout scm
                    env.TAG = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim()
                    echo "Building commit ${env.GIT_COMMIT} as tag ${env.TAG}"
                }
            }
        }

        stage('Verify') {
            steps {
                sh 'ruff check .'
            }
        }

        stage('Build and tag') {
            steps {
                sh 'docker build -f services/gateway/Dockerfile -t "${GATEWAY_IMAGE}:${TAG}" .'
                sh 'docker build -f services/ui/Dockerfile -t "${UI_IMAGE}:${TAG}" .'
            }
        }

        stage('Push') {
            when { expression { params.REGISTRY?.trim() } }
            steps {
                sh '''
                    set -e
                    docker tag "${GATEWAY_IMAGE}:${TAG}" "${REGISTRY}/${GATEWAY_IMAGE}:${TAG}"
                    docker push "${REGISTRY}/${GATEWAY_IMAGE}:${TAG}"
                    docker tag "${UI_IMAGE}:${TAG}" "${REGISTRY}/${UI_IMAGE}:${TAG}"
                    docker push "${REGISTRY}/${UI_IMAGE}:${TAG}"
                '''
            }
        }

        stage('Load into kind') {
            steps {
                // The local kind demo cluster has no registry mirror, so the
                // built images are imported into both nodes before rollout.
                sh '''
                    set -e
                    docker save -o /tmp/gateway.tar "${GATEWAY_IMAGE}:${TAG}"
                    docker save -o /tmp/ui.tar "${UI_IMAGE}:${TAG}"
                    for node in idea-validator-control-plane idea-validator-worker; do
                        docker exec -i "$node" ctr -n k8s.io images import - < /tmp/gateway.tar
                        docker exec -i "$node" ctr -n k8s.io images import - < /tmp/ui.tar
                    done
                    rm -f /tmp/gateway.tar /tmp/ui.tar
                '''
            }
        }

        stage('Deploy to test cluster') {
            steps {
                script { env.DEPLOYED = 'true' }
                sh 'kubectl -n "${NAMESPACE}" set image deployment/gateway gateway="${GATEWAY_IMAGE}:${TAG}"'
                sh 'kubectl -n "${NAMESPACE}" set image deployment/ui ui="${UI_IMAGE}:${TAG}"'
                sh 'kubectl -n "${NAMESPACE}" rollout status deployment/gateway --timeout=180s'
                sh 'kubectl -n "${NAMESPACE}" rollout status deployment/ui --timeout=180s'
            }
        }

        stage('Smoke test') {
            steps {
                sh '''
                    set -e
                    curl -fsS http://host.docker.internal:8080/api/health
                    curl -fsS http://host.docker.internal:8080/config.js
                '''
            }
        }

        stage('Nightly evaluation') {
            when { expression { params.NIGHTLY } }
            steps {
                sh '''
                    set -e
                    kubectl -n "${NAMESPACE}" delete job retrieval-evaluation --ignore-not-found
                    sed "s/IMAGE_SHA/${TAG}/g" k8s/retrieval-evaluation.yaml | kubectl -n "${NAMESPACE}" apply -f -
                    kubectl -n "${NAMESPACE}" wait --for=condition=Complete job/retrieval-evaluation --timeout=1800s
                '''
            }
        }
    }

    post {
        failure {
            script {
                if (env.DEPLOYED == 'true') {
                    echo 'Rolling back the failed release'
                    sh 'kubectl -n "${NAMESPACE}" rollout undo deployment/gateway || true'
                    sh 'kubectl -n "${NAMESPACE}" rollout undo deployment/ui || true'
                    sh 'kubectl -n "${NAMESPACE}" rollout status deployment/gateway --timeout=180s || true'
                    sh 'kubectl -n "${NAMESPACE}" rollout status deployment/ui --timeout=180s || true'
                }
            }
        }
    }
}
