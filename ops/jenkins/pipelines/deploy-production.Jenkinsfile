// Deploy-Production: started by a person. Releases a commit that passed School-ERP-Pipeline on main,
// using the same image digests QA tested. HostDzire's release wrapper does the work and applies its
// own checks; this server never sees the database address or application secrets.

def alert(String subject) {
  echo subject
  if (env.ALERT_EMAIL) { mail to: env.ALERT_EMAIL, subject: "School ERP: ${subject}", body: "${currentBuild.description}\n${env.BUILD_URL}" }
}

pipeline {
  agent none

  parameters {
    string(name: 'GIT_SHA', description: 'Full commit SHA to release')
    string(name: 'PIPELINE_BUILD', defaultValue: '', description: 'School-ERP-Pipeline build number on main. Empty: the latest successful one')
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '200'))
    disableConcurrentBuilds()
    timeout(time: 30, unit: 'HOURS')
    timestamps()
  }

  environment { LIVE_URL = 'https://163.227.192.33' }

  stages {
    stage('Evidence') {
      agent { label 'release' }
      steps {
        script {
          if (!(params.GIT_SHA ==~ /[0-9a-f]{40}/)) { error 'GIT_SHA must be a full commit SHA' }
          if (!env.RELEASE_APPROVERS || !env.DATABASE_APPROVERS) { error 'RELEASE_APPROVERS and DATABASE_APPROVERS must be set in casc.yaml' }
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${params.GIT_SHA.take(7)}"
          currentBuild.description = "production ${params.GIT_SHA}"

          // This file exists only if the tests, scans, images and QA all passed for that commit.
          sh 'rm -f release.properties'
          copyArtifacts projectName: '/School-ERP-Pipeline/main', filter: 'release.properties',
            selector: params.PIPELINE_BUILD ? specific(params.PIPELINE_BUILD) : lastSuccessful()
          def release = [:]
          readFile('release.properties').readLines().each { line ->
            def parts = line.trim().split('=', 2)
            if (parts.size() == 2) { release[parts[0]] = parts[1] }
          }
          if (release.GIT_SHA != params.GIT_SHA) {
            error "That pipeline build tested ${release.GIT_SHA}. Set PIPELINE_BUILD to the build that tested ${params.GIT_SHA}."
          }
          env.BACKEND_IMAGE = release.BACKEND_IMAGE
          env.FRONTEND_IMAGE = release.FRONTEND_IMAGE
          env.STUDENT_SHA = release.STUDENT_SHA
          env.STUDENT_IMAGE = release.STUDENT_IMAGE
          if (!(env.STUDENT_SHA ==~ /[0-9a-f]{40}/) || !(env.STUDENT_IMAGE ==~ /ghcr\.io\/neelcortex-abhyant\/school-erp-student-web@sha256:[0-9a-f]{64}/)) {
            error 'That pipeline build has no student web release. Run School-ERP-Pipeline on main again.'
          }
          currentBuild.description = "production ${params.GIT_SHA}\n${env.BACKEND_IMAGE}\n${env.FRONTEND_IMAGE}\n${env.STUDENT_IMAGE}"
        }
      }
    }

    stage('Approval') {
      options { timeout(time: 24, unit: 'HOURS') }
      steps {
        script {
          env.APPROVED_BY = input(
            id: 'Release',
            message: "Release ${params.GIT_SHA} to ${env.LIVE_URL}?", ok: 'Release',
            submitter: env.RELEASE_APPROVERS, submitterParameter: 'APPROVED_BY')
          currentBuild.description += "\napproved by ${env.APPROVED_BY}"
        }
      }
    }

    stage('Backup and migration') {
      steps {
        // Always runs: it takes the verified backup, and applies migrations only if some are pending
        // and a database approver accepts the SQL.
        build job: '/Release/Database-Migration', parameters: [
          string(name: 'GIT_SHA', value: params.GIT_SHA),
          string(name: 'BACKEND_IMAGE', value: env.BACKEND_IMAGE),
          booleanParam(name: 'APPLY', value: true),
        ]
      }
    }

    stage('Deploy') {
      agent { label 'release' }
      steps {
        withCredentials([
          sshUserPrivateKey(credentialsId: 'hostdzire-deploy-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
        ]) {
          script {
            def code = sh(returnStatus: true, script: 'bash ops/ci/hostdzire.sh deploy "$GIT_SHA" "$BACKEND_IMAGE" "$FRONTEND_IMAGE" "$STUDENT_SHA" "$STUDENT_IMAGE"')
            if (code == 20) { env.OUTCOME = 'BLOCKED'; error 'BLOCKED by a safety check on HostDzire. Nothing changed.' }
            if (code == 30) { env.OUTCOME = 'ROLLED BACK'; error 'The release failed its checks. HostDzire restored the previous one.' }
            if (code != 0) { env.OUTCOME = 'NEEDS ATTENTION'; error "The release ended with code ${code}. Check HostDzire now." }
            env.DEPLOYED = 'true'
          }
        }
      }
    }

    stage('Verify public address') {
      agent { label 'release' }
      steps {
        withCredentials([usernamePassword(credentialsId: 'live-smoke-account', usernameVariable: 'SMOKE_EMAIL', passwordVariable: 'SMOKE_PASSWORD')]) {
          retry(3) {
            sleep 5
            sh 'python3 ops/ci/smoke_test.py live "$LIVE_URL" "$GIT_SHA"'
          }
        }
      }
    }
  }

  post {
    success { script { alert("released ${params.GIT_SHA.take(7)}, approved by ${env.APPROVED_BY}") } }
    aborted { script { alert("release of ${params.GIT_SHA.take(7)} was not approved or was stopped") } }
    failure {
      script {
        // The wrapper was satisfied but the public address was not: put the previous release back.
        if (env.DEPLOYED == 'true') {
          def result = build(job: '/Release/Rollback', propagate: false, parameters: [
            string(name: 'REASON', value: "public checks failed for ${params.GIT_SHA}"),
          ]).result
          env.OUTCOME = result == 'SUCCESS' ? 'ROLLED BACK' : 'NEEDS ATTENTION: ROLLBACK FAILED'
        }
        alert("release of ${params.GIT_SHA.take(7)} failed: ${env.OUTCOME ?: 'stopped before deployment'}")
      }
    }
  }
}
