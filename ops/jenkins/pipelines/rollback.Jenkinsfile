// Rollback: puts the previous backend and frontend images back together. Never touches the database.
// Started by a release approver, or by Deploy-Production when the public checks fail.

pipeline {
  agent { label 'release' }

  parameters { string(name: 'REASON', description: 'Why (kept in the build history)') }

  options {
    buildDiscarder(logRotator(numToKeepStr: '200'))
    disableConcurrentBuilds()
    timeout(time: 20, unit: 'MINUTES')
    timestamps()
  }

  environment { LIVE_URL = 'https://163.227.192.33' }

  stages {
    stage('Restore') {
      steps {
        script {
          if (!params.REASON?.trim()) { error 'Give a reason' }
          // Any job here can call another. Only a person or a failed release may roll back.
          def person = currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')
          def release = currentBuild.upstreamBuilds.any { it.fullProjectName == 'Release/Deploy-Production' }
          if (!person && !release) { error 'Start this yourself, or let Deploy-Production start it' }
          currentBuild.description = params.REASON
          withCredentials([
            sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
          ]) {
            sh 'bash ops/ci/hostdzire.sh rollback >rollback.txt || code=$?; cat rollback.txt; exit ${code:-0}'
          }
          env.RESTORED_SHA = sh(script: "sed -n 's/^RESTORED_SHA=//p' rollback.txt", returnStdout: true).trim()
          currentBuild.displayName = "#${env.BUILD_NUMBER} to ${env.RESTORED_SHA.take(7)}"
          archiveArtifacts 'rollback.txt'
        }
      }
    }

    stage('Verify') {
      steps {
        withCredentials([usernamePassword(credentialsId: 'live-smoke-account', usernameVariable: 'SMOKE_EMAIL', passwordVariable: 'SMOKE_PASSWORD')]) {
          retry(3) {
            sleep 5
            sh 'python3 ops/ci/smoke_test.py live "$LIVE_URL" "$RESTORED_SHA"'
          }
        }
      }
    }
  }

  post {
    always {
      script {
        def subject = "rollback ${currentBuild.currentResult}: ${env.RESTORED_SHA ?: 'no release restored'}"
        echo subject
        if (env.ALERT_EMAIL) { mail to: env.ALERT_EMAIL, subject: "School ERP: ${subject}", body: "${params.REASON}\n${env.BUILD_URL}" }
      }
    }
  }
}
