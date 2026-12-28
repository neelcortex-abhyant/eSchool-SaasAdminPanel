// Database-Migration: shows pending migrations. Applies them only when Deploy-Production calls it, after
// a database approver has read the SQL and a new backup has been restored successfully.
// There is no downgrade here by design.

pipeline {
  agent none

  parameters {
    string(name: 'GIT_SHA', description: 'Full commit SHA')
    string(name: 'BACKEND_IMAGE', description: 'Backend image with @sha256 digest')
    booleanParam(name: 'APPLY', defaultValue: false, description: 'Only honoured when Deploy-Production starts this job')
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '200'))
    disableConcurrentBuilds()
    timeout(time: 26, unit: 'HOURS')
    timestamps()
  }

  stages {
    stage('Plan') {
      agent { label 'release' }
      steps {
        script {
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${params.GIT_SHA.take(7)}"
          def fromRelease = currentBuild.upstreamBuilds.any { it.fullProjectName == 'Release/Deploy-Production' }
          env.DO_APPLY = "${params.APPLY && fromRelease}"
          withCredentials([
            sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
          ]) {
            sh 'bash ops/ci/hostdzire.sh migrate-plan "$GIT_SHA" "$BACKEND_IMAGE" >plan.txt || code=$?; cat plan.txt; exit ${code:-0}'
          }
          archiveArtifacts 'plan.txt'
          // The first five lines are NAME=value; the SQL follows.
          def plan = [:]
          readFile('plan.txt').readLines().take(5).each { line ->
            def parts = line.trim().split('=', 2)
            if (parts.size() == 2) { plan[parts[0]] = parts[1] }
          }
          if (!(plan.PENDING in ['0', '1']) || !(plan.RISKY in ['0', '1'])) { error 'The plan could not be read' }
          env.CURRENT = plan.CURRENT
          env.HEAD = plan.HEAD
          env.PENDING = plan.PENDING
          env.RISKY = plan.RISKY
          env.SQL_HASH = plan.SQL_SHA256
          currentBuild.description = env.PENDING == '1' ? "${env.CURRENT} to ${env.HEAD}${env.RISKY == '1' ? ' RISKY' : ''}" : "nothing pending at ${env.CURRENT}"
        }
      }
    }

    stage('Database approval') {
      when { expression { env.DO_APPLY == 'true' && env.PENDING == '1' } }
      options { timeout(time: 24, unit: 'HOURS') }
      steps {
        script {
          def warning = env.RISKY == '1' ? 'RISKY: this SQL can lose data or break the running version. ' : ''
          env.APPROVED_BY = input(
            id: 'Migrate',
            message: "${warning}Migrate production from ${env.CURRENT} to ${env.HEAD}? Read plan.txt in this build first.",
            ok: env.RISKY == '1' ? 'Accept the risk and migrate' : 'Migrate',
            submitter: env.DATABASE_APPROVERS, submitterParameter: 'APPROVED_BY')
          currentBuild.description += ", approved by ${env.APPROVED_BY}"
        }
      }
    }

    stage('Verified backup') {
      when { expression { env.DO_APPLY == 'true' } }
      agent { label 'release' }
      steps {
        withCredentials([
          sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
        ]) { sh 'bash ops/ci/hostdzire.sh backup' }
      }
    }

    stage('Migrate') {
      when { expression { env.DO_APPLY == 'true' && env.PENDING == '1' } }
      agent { label 'release' }
      steps {
        withCredentials([
          sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
        ]) {
          // The wrapper refuses if the SQL differs from what was approved.
          sh '''
            set -eu
            risk=; [ "$RISKY" = 0 ] || risk=allow-risky
            bash ops/ci/hostdzire.sh migrate "$GIT_SHA" "$BACKEND_IMAGE" "$CURRENT" "$HEAD" "$SQL_HASH" $risk
          '''
        }
      }
    }
  }
}
