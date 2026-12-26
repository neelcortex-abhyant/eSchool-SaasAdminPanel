// Frontend-CI: called by School-ERP-Pipeline with an exact commit. Uses no credentials beyond reading
// the repository.

pipeline {
  agent { label 'docker' }

  parameters { string(name: 'GIT_SHA', description: 'Full commit SHA to test') }

  options {
    buildDiscarder(logRotator(numToKeepStr: '50'))
    skipDefaultCheckout()
    timeout(time: 45, unit: 'MINUTES')
    timestamps()
  }

  // Node 22, as in the image. On Node 25 and later the tests fail: Node's own localStorage hides jsdom's.
  environment { NODE = 'node:22-bookworm-slim' }

  stages {
    stage('Checkout') {
      steps {
        script {
          if (!(params.GIT_SHA ==~ /[0-9a-f]{40}/)) { error 'GIT_SHA must be a full commit SHA' }
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${params.GIT_SHA.take(7)}"
          currentBuild.description = params.GIT_SHA
        }
        cleanWs()
        checkout scmGit(branches: [[name: params.GIT_SHA]], userRemoteConfigs: scm.userRemoteConfigs)
        sh '''
          set -eu
          test "$(git rev-parse HEAD)" = "$GIT_SHA"
          printf '%s\\n' '#!/bin/sh' \
            'exec docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e CI=1 -e NEXT_TELEMETRY_DISABLED=1 \\' \
            '  -v "$WORKSPACE:/src" -w /src/admin-web "$NODE" sh -c "$1"' >run
          chmod +x run
        '''
      }
    }

    stage('Install') {
      steps { sh './run "npm ci --no-audit --no-fund"' }
    }

    stage('Lint') {
      steps {
        // Findings from before CI existed: shown as a warning until they are fixed.
        catchError(buildResult: 'SUCCESS', stageResult: 'UNSTABLE') { sh './run "npm run lint"' }
      }
    }

    stage('Types') {
      steps { sh './run "npx tsc --noEmit --incremental false"' }
    }

    stage('Tests') {
      steps { sh './run "npx vitest run --reporter=default --reporter=junit --outputFile.junit=/src/frontend.xml"' }
    }

    stage('Production build') {
      steps { sh './run "BUILD_STANDALONE=1 npm run build && test -f .next/standalone/server.js"' }
    }
  }

  post {
    always {
      junit testResults: '*.xml', allowEmptyResults: true
      cleanWs()
    }
  }
}
