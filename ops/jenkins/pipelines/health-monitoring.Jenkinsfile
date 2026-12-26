// Health-Monitoring: every 5 minutes, the public address and the server's own readings.
// Alerts once when something breaks and once when it recovers.

pipeline {
  agent { label 'release' }

  triggers { cron('H/5 * * * *') }

  options {
    buildDiscarder(logRotator(numToKeepStr: '600'))
    disableConcurrentBuilds()
    timeout(time: 4, unit: 'MINUTES')
    timestamps()
  }

  environment { LIVE_URL = 'https://163.227.192.33' }

  stages {
    stage('Check') {
      steps {
        withCredentials([
          sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
        ]) {
          sh '''
            set -eu
            bash ops/ci/hostdzire.sh status >status.txt
            sha=$(sed -n 's/^RELEASE_SHA=//p' status.txt | head -n 1)
            code=0
            python3 ops/ci/smoke_test.py health "$LIVE_URL" "$sha" || code=1
            bash ops/ci/hostdzire.sh report || code=1
            exit $code
          '''
        }
      }
    }
  }

  post {
    changed {
      script {
        def state = currentBuild.currentResult == 'SUCCESS' ? 'recovered' : 'problem found'
        // The first build has nothing to recover from.
        if (env.ALERT_EMAIL && (currentBuild.previousBuild || state != 'recovered')) {
          mail to: env.ALERT_EMAIL, subject: "School ERP health: ${state}", body: "${env.BUILD_URL}console"
        }
      }
    }
  }
}
