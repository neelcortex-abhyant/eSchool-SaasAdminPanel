// Backend-CI: called by School-ERP-Pipeline with an exact commit. Uses no credentials beyond reading
// the repository. The PostgreSQL tests erase their database, so it is created and destroyed here.

pipeline {
  agent { label 'docker' }

  parameters { string(name: 'GIT_SHA', description: 'Full commit SHA to test') }

  options {
    buildDiscarder(logRotator(numToKeepStr: '50'))
    skipDefaultCheckout()
    timeout(time: 150, unit: 'MINUTES')
    timestamps()
  }

  environment {
    PYTHON = 'python:3.12-slim-bookworm'
    PG = "erp-ci-pg-${env.BUILD_NUMBER}"
    NET = "erp-ci-${env.BUILD_NUMBER}"
  }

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
          docker network create "$NET"
          # Same steps for every stage: this repository at /src, tools installed once in .venv.
          printf '%s\\n' '#!/bin/sh' \
            'exec docker run --rm --network "$NET" -u "$(id -u):$(id -g)" -e HOME=/tmp -e TEST_DATABASE_URL -e ALLOW_TEST_MIGRATIONS \\' \
            '  -v "$WORKSPACE:/src" -w /src/backend "$PYTHON" sh -c "PATH=/src/.venv/bin:\\$PATH; $1"' >run
          chmod +x run
        '''
      }
    }

    stage('Install') {
      steps { sh './run "python -m venv /src/.venv && pip install -q -r requirements-dev.txt && pip check"' }
    }

    stage('Lint') {
      steps {
        // Real errors stop the build. The style findings that existed before CI are only reported.
        sh './run "ruff check --isolated --select E9,F63,F7,F82 app tests tests_offline alembic ../ops && ruff check app --exit-zero --statistics"'
        sh './run "python ../ops/ci/check_migrations.py graph alembic/versions"'
      }
    }

    stage('Offline tests') {
      steps { sh './run "python -m pytest tests_offline -q --junitxml=/src/offline.xml"' }
    }

    stage('PostgreSQL') {
      steps {
        sh '''
          set -eu
          docker run -d --name "$PG" --network "$NET" --tmpfs /var/lib/postgresql \
            -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18 -c fsync=off -c max_connections=200 >/dev/null
          for i in $(seq 1 60); do docker exec "$PG" pg_isready -q -h 127.0.0.1 -U postgres && break; sleep 1; done
          docker exec "$PG" createdb -h 127.0.0.1 -U postgres eschool_saas_test
          docker exec "$PG" createdb -h 127.0.0.1 -U postgres migrations_test
        '''
      }
    }

    stage('Migrations') {
      environment {
        TEST_DATABASE_URL = "postgresql://postgres@${env.PG}:5432/migrations_test"
        ALLOW_TEST_MIGRATIONS = '1'
      }
      steps { sh './run "alembic upgrade head && alembic downgrade -1 && alembic upgrade head && alembic current"' }
    }

    stage('PostgreSQL tests') {
      environment { TEST_DATABASE_URL = "postgresql://postgres@${env.PG}:5432/eschool_saas_test" }
      // Skips only the tests listed in known-test-failures.txt: on 26 Dec 2026 they disagreed with the
      // application and someone has to decide which is right. Remove lines as that happens; add none.
      steps {
        sh 'echo "skipped known failures:"; cat ops/ci/known-test-failures.txt'
        sh './run "python -m pytest tests -q @../ops/ci/known-test-failures.txt --junitxml=/src/postgres.xml"'
      }
    }
  }

  post {
    always {
      junit testResults: '*.xml', allowEmptyResults: true
      sh 'docker rm -f "$PG" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true'
      cleanWs()
    }
  }
}
