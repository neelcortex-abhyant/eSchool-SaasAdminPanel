// Deploy-QA: runs the exact published images on this server with an empty PostgreSQL and made-up
// data, then tests them through production's Nginx routing. Called by School-ERP-Pipeline.

pipeline {
  agent { label 'docker' }

  parameters {
    string(name: 'GIT_SHA', description: 'Full commit SHA')
    string(name: 'BACKEND_IMAGE', description: 'Backend image with @sha256 digest')
    string(name: 'FRONTEND_IMAGE', description: 'Frontend image with @sha256 digest')
    string(name: 'STUDENT_SHA', description: 'Full commit SHA the student-web image was built from')
    string(name: 'STUDENT_IMAGE', description: 'Student-web image with @sha256 digest')
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '50'))
    disableConcurrentBuilds()
    timeout(time: 30, unit: 'MINUTES')
    timestamps()
  }

  environment {
    API_IMAGE = "${params.BACKEND_IMAGE}"
    WEB_IMAGE = "${params.FRONTEND_IMAGE}"
    STUDENT_IMAGE = "${params.STUDENT_IMAGE}"
    COMPOSE = 'docker compose -f ops/ci/docker-compose.qa.yml --env-file .qa.env'
  }

  stages {
    stage('Prepare') {
      steps {
        script {
          def images = [params.BACKEND_IMAGE, params.FRONTEND_IMAGE]
          if (!(params.GIT_SHA ==~ /[0-9a-f]{40}/) || !images.every { it ==~ /ghcr\.io\/neelcortex-abhyant\/school-erp-(backend|frontend)@sha256:[0-9a-f]{64}/ }) {
            error 'Expected a full commit SHA and two image digests'
          }
          if (!(params.STUDENT_SHA ==~ /[0-9a-f]{40}/) || !(params.STUDENT_IMAGE ==~ /ghcr\.io\/neelcortex-abhyant\/school-erp-student-web@sha256:[0-9a-f]{64}/)) {
            error 'Expected a student-web commit SHA and image digest'
          }
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${params.GIT_SHA.take(7)}"
          currentBuild.description = "QA ${params.GIT_SHA}"
        }
        // Made for this run only.
        sh '''
          set +x -eu
          umask 077
          for name in QA_DB_PASSWORD QA_SESSION_SECRET QA_PASSWORD; do echo "$name=$(openssl rand -hex 24)"; done >.qa.env
        '''
        sh '$COMPOSE --profile tools down -v --remove-orphans'
      }
    }

    stage('Migrate empty database') {
      steps { sh '$COMPOSE run --rm migrate' }
    }

    stage('Start') {
      steps { sh '$COMPOSE up -d --wait --wait-timeout 180 api web student-web nginx' }
    }

    stage('Verify') {
      steps {
        sh '$COMPOSE run --rm smoke python seed_qa.py http://nginx'
        sh '$COMPOSE run --rm smoke python smoke_test.py qa http://nginx "$GIT_SHA"'
      }
    }
  }

  post {
    unsuccessful { sh '$COMPOSE logs --no-color --tail 200 api web student-web nginx || true' }
    always {
      sh '$COMPOSE --profile tools down -v --remove-orphans || true; rm -f .qa.env'
    }
  }
}
