// Backup-Verification: daily, after HostDzire's 02:15 UTC backup. Restores the newest backup into a
// throwaway PostgreSQL there. No data comes to this server.

pipeline {
  agent { label 'release' }

  triggers { cron('TZ=UTC\n45 3 * * *') }

  options {
    buildDiscarder(logRotator(numToKeepStr: '120'))
    disableConcurrentBuilds()
    timeout(time: 20, unit: 'MINUTES')
    timestamps()
  }

  stages {
    stage('Restore newest backup') {
      steps {
        withCredentials([
          sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
        ]) {
          // The backup's age and offsite copy are part of Health-Monitoring's report.
          sh 'bash ops/ci/hostdzire.sh verify-backup'
        }
      }
    }
  }

  post {
    unsuccessful {
      script {
        if (env.ALERT_EMAIL) { mail to: env.ALERT_EMAIL, subject: 'School ERP: BACKUP CHECK FAILED', body: "${env.BUILD_URL}console" }
      }
    }
  }
}
