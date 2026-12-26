// School-ERP-Pipeline: takes one commit from push to QA. Runs on every branch; images and QA on main only.
// Production is a separate job, started by a person: ops/jenkins/pipelines/deploy-production.Jenkinsfile.

pipeline {
  agent none

  options {
    buildDiscarder(logRotator(numToKeepStr: '50', artifactNumToKeepStr: '50'))
    disableConcurrentBuilds()
    timeout(time: 4, unit: 'HOURS')
    timestamps()
    copyArtifactPermission('/Release/Deploy-Production')
  }

  environment {
    BACKEND_REPO = 'ghcr.io/neelcortex-abhyant/school-erp-backend'
    FRONTEND_REPO = 'ghcr.io/neelcortex-abhyant/school-erp-frontend'
    TRIVY = 'aquasec/trivy:0.77.0'
    GITLEAKS = 'zricethezav/gitleaks:v8.30.1'
  }

  stages {
    stage('Commit') {
      agent { label 'docker' }
      steps {
        script {
          env.GIT_SHA = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.GIT_SHA.take(7)}"
          currentBuild.description = "${env.BRANCH_NAME} ${env.GIT_SHA}"
        }
      }
    }

    stage('Checks') {
      parallel {
        stage('Backend-CI') {
          steps { build job: '/Backend-CI', parameters: [string(name: 'GIT_SHA', value: env.GIT_SHA)] }
        }
        stage('Frontend-CI') {
          steps { build job: '/Frontend-CI', parameters: [string(name: 'GIT_SHA', value: env.GIT_SHA)] }
        }
        stage('Secrets and dependencies') {
          agent { label 'docker' }
          steps {
            sh '''
              set -eu
              docker run --rm -v "$WORKSPACE:/repo:ro" "$GITLEAKS" dir /repo --no-banner --redact --config /repo/.gitleaks.toml
              docker run --rm -v "$WORKSPACE:/repo:ro" -v trivy-cache:/root/.cache "$TRIVY" fs /repo \
                --scanners vuln --severity CRITICAL --ignore-unfixed --ignorefile /repo/.trivyignore.yaml --exit-code 1
            '''
          }
        }
      }
    }

    stage('Images') {
      when { branch 'main' }
      agent { label 'docker' }
      environment {
        // Registry login lives in this workspace only and is removed below.
        DOCKER_CONFIG = "${env.WORKSPACE}/.docker-login"
      }
      steps {
        withCredentials([usernamePassword(credentialsId: 'ghcr-push', usernameVariable: 'GHCR_USER', passwordVariable: 'GHCR_TOKEN')]) {
          sh 'set +x; mkdir -p "$DOCKER_CONFIG"; printf %s "$GHCR_TOKEN" | docker login ghcr.io -u "$GHCR_USER" --password-stdin'
        }
        sh '''
          set -eu
          test "$(git rev-parse HEAD)" = "$GIT_SHA"

          publish() {  # <repository> <name> <build arguments...>
            repo=$1; name=$2; shift 2
            # A tag is written once. Building the same commit again reuses its image.
            if docker pull -q "$repo:$GIT_SHA" >/dev/null 2>&1; then
              echo "$name: already published"
            else
              docker build --pull --build-arg RELEASE_GIT_SHA="$GIT_SHA" -t "$repo:$GIT_SHA" "$@"
            fi
            docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v trivy-cache:/root/.cache \
              -v "$WORKSPACE/.trivyignore.yaml:/ignore.yaml:ro" "$TRIVY" image "$repo:$GIT_SHA" \
              --severity CRITICAL --ignore-unfixed --ignorefile /ignore.yaml --exit-code 1
            docker push -q "$repo:$GIT_SHA"
            docker inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$repo:$GIT_SHA" | grep "^$repo@sha256:" | head -n 1 >"$name.digest"
            test -s "$name.digest"
          }
          publish "$BACKEND_REPO" backend -f ops/hostdzire/Dockerfile backend
          publish "$FRONTEND_REPO" frontend admin-web
        '''
        script {
          env.BACKEND_IMAGE = readFile('backend.digest').trim()
          env.FRONTEND_IMAGE = readFile('frontend.digest').trim()
        }
      }
      post {
        always { sh 'rm -rf "$DOCKER_CONFIG"; docker image prune -f --filter until=168h >/dev/null' }
      }
    }

    stage('Deploy-QA') {
      when { branch 'main' }
      steps {
        build job: '/Deploy-QA', parameters: [
          string(name: 'GIT_SHA', value: env.GIT_SHA),
          string(name: 'BACKEND_IMAGE', value: env.BACKEND_IMAGE),
          string(name: 'FRONTEND_IMAGE', value: env.FRONTEND_IMAGE),
        ]
      }
    }

    stage('Release record') {
      when { branch 'main' }
      agent { label 'docker' }
      steps {
        // Exists only when every stage above passed. Deploy-Production accepts nothing else.
        writeFile file: 'release.properties', text: """\
          GIT_SHA=${env.GIT_SHA}
          BACKEND_IMAGE=${env.BACKEND_IMAGE}
          FRONTEND_IMAGE=${env.FRONTEND_IMAGE}
          """.stripIndent()
        archiveArtifacts artifacts: 'release.properties', fingerprint: true
      }
    }
  }

  post {
    failure {
      script {
        if (env.BRANCH_NAME == 'main' && env.ALERT_EMAIL) {
          mail to: env.ALERT_EMAIL, subject: "School ERP: main failed at ${env.GIT_SHA?.take(7)}", body: env.BUILD_URL
        }
      }
    }
  }
}
