// eschoolsaas-frontend-release: builds one frontend at an exact commit, publishes it to GHCR, and after
// a person approves, runs that digest on HostDzire. The backend and the database are not involved.
//
// Credentials: github-creds (read both repositories), ghcr-push (registry user and token with
// write:packages), hostdzire-frontend-ssh (key for the restricted deploy-web account).

def SITES = [
  'admin-web': [
    source: 'https://github.com/neelcortex-abhyant/eSchool-SaasAdminPanel.git',
    image: 'ghcr.io/neelcortex-abhyant/school-erp-frontend',
    args: '', runEnv: '-e BACKEND_URL=http://127.0.0.1:9', path: '/login', url: 'https://instituteera.in/login',
  ],
  'student-web': [
    source: 'https://github.com/neelcortex-abhyant/eSchool-SaasStudentWebCode.git',
    image: 'ghcr.io/neelcortex-abhyant/school-erp-student-web',
    // Served at the root of its own domain, not under /student. API calls stay on that domain.
    args: '--build-arg NEXT_PUBLIC_BASE_PATH= --build-arg NEXT_PUBLIC_STUDENT_API_URL=',
    runEnv: '-e NEXT_PUBLIC_BASE_PATH=', path: '/student/auth/login', url: 'https://student.instituteera.in/student/auth/login',
  ],
]

pipeline {
  agent none

  parameters {
    choice(name: 'APP', choices: ['admin-web', 'student-web'], description: 'Which frontend')
    string(name: 'GIT_SHA', description: 'Full commit SHA in that frontend\'s own repository')
    booleanParam(name: 'DEPLOY', defaultValue: false, description: 'Off: build and publish only. On: ask for approval, then deploy to HostDzire')
    booleanParam(name: 'VERIFY_PUBLIC', defaultValue: true, description: 'Check the public address afterwards. Turn off for the first release, before Nginx points to it')
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '50'))
    skipDefaultCheckout()
    disableConcurrentBuilds()
    timeout(time: 26, unit: 'HOURS')
    timestamps()
  }

  // Docker resolves mounts on the host, where /var/jenkins_home is /srv/jenkins/home.
  environment {
    HOST_HOME = '/srv/jenkins/home'
    TRIVY = 'aquasec/trivy:0.77.0'
    DEPLOY_HOST = '163.227.192.33'
  }

  stages {
    stage('Publish') {
      agent { label 'docker' }
      options { timeout(time: 90, unit: 'MINUTES') }
      environment {
        // Registry login lives in this workspace only and is removed below.
        DOCKER_CONFIG = "${env.WORKSPACE}/.docker-login"
        TEST_NAME = "erp-frontend-test-${env.BUILD_NUMBER}"
      }
      steps {
        script {
          if (!(params.GIT_SHA ==~ /[0-9a-f]{40}/)) { error 'GIT_SHA must be a full commit SHA' }
          def site = SITES[params.APP]
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${params.APP} ${params.GIT_SHA.take(7)}"
          env.REPO = site.image
          env.BUILD_ARGS = site.args
          env.RUN_ENV = site.runEnv
          env.TEST_PATH = site.path
          env.PUBLIC_URL = site.url
          cleanWs()
          dir('ops') { checkout scm }
          dir('src') {
            checkout scmGit(branches: [[name: params.GIT_SHA]], userRemoteConfigs: [[url: site.source, credentialsId: 'github-creds']])
          }
        }
        stash name: 'known-hosts', includes: 'ops/ops/ci/hostdzire_known_hosts'
        withCredentials([usernamePassword(credentialsId: 'ghcr-push', usernameVariable: 'GHCR_USER', passwordVariable: 'GHCR_TOKEN')]) {
          sh 'set +x; mkdir -p "$DOCKER_CONFIG"; printf %s "$GHCR_TOKEN" | docker login ghcr.io -u "$GHCR_USER" --password-stdin'
        }
        sh '''
          set -eu
          test "$(git -C src rev-parse HEAD)" = "$GIT_SHA"
          tag="$REPO:$GIT_SHA"
          # A tag is written once. Building the same commit again reuses its image.
          if docker pull -q "$tag" >/dev/null 2>&1; then
            echo "already published"
          else
            # The build stage gets a name so it can be removed below; unnamed leftovers would fill the disk.
            # Memory is limited because live sites share this machine. BUILD_ARGS is split on purpose.
            # Jenkins drops empty variables, so admin-web has none.
            options="--memory 1800m --memory-swap 2800m ${BUILD_ARGS:-}"
            docker build --pull $options --target build -t "$TEST_NAME:build" "src/$APP"
            docker build $options --build-arg RELEASE_GIT_SHA="$GIT_SHA" -t "$tag" "src/$APP"
          fi
          docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v trivy-cache:/root/.cache \
            -v "$HOST_HOME${WORKSPACE#/var/jenkins_home}/ops/.trivyignore.yaml:/ignore.yaml:ro" "$TRIVY" image "$tag" \
            --scanners vuln --severity CRITICAL --ignore-unfixed --ignorefile /ignore.yaml --exit-code 1

          # The page must really open before the image is published.
          docker run -d --name "$TEST_NAME" --memory 512m $RUN_ENV "$tag" >/dev/null
          opened=no
          for i in $(seq 1 30); do
            if docker exec "$TEST_NAME" node -e "fetch('http://127.0.0.1:3000$TEST_PATH').then(r=>process.exit(r.status===200?0:1),()=>process.exit(1))"; then opened=yes; break; fi
            sleep 2
          done
          test "$opened" = yes || { docker logs --tail 40 "$TEST_NAME"; exit 1; }

          docker push -q "$tag"
          docker inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$tag" | grep "^$REPO@sha256:" | head -n 1 >image.digest
          test -s image.digest
        '''
        script {
          env.IMAGE = readFile('image.digest').trim()
          currentBuild.description = "${params.APP} ${params.GIT_SHA}\n${env.IMAGE}"
          echo "Published ${env.IMAGE}"
        }
      }
      post {
        always {
          sh '''
            docker rm -f "$TEST_NAME" >/dev/null 2>&1 || true
            docker rmi "$TEST_NAME:build" "$REPO:$GIT_SHA" >/dev/null 2>&1 || true
            rm -rf "$DOCKER_CONFIG"
          '''
          cleanWs()
        }
      }
    }

    // No agent here, so waiting for a person doesn't hold up the other projects' builds.
    stage('Approval') {
      when { expression { params.DEPLOY } }
      options { timeout(time: 24, unit: 'HOURS') }
      steps {
        script {
          def by = input(message: "Deploy ${params.APP} ${params.GIT_SHA.take(7)} to HostDzire?", ok: 'Deploy', submitterParameter: 'BY')
          currentBuild.description += "\napproved by ${by}"
        }
      }
    }

    stage('Deploy') {
      when { expression { params.DEPLOY } }
      agent { label 'docker' }
      options { timeout(time: 20, unit: 'MINUTES') }
      steps {
        unstash 'known-hosts'
        withCredentials([
          usernamePassword(credentialsId: 'ghcr-push', usernameVariable: 'GHCR_USER', passwordVariable: 'GHCR_TOKEN'),
          sshUserPrivateKey(credentialsId: 'hostdzire-frontend-ssh', keyFileVariable: 'DEPLOY_KEY', usernameVariable: 'DEPLOY_USER'),
        ]) {
          script {
            // The registry login goes over SSH for this one pull; HostDzire doesn't keep it.
            def code = sh(returnStatus: true, script: '''
              set +x
              printf '%s\\n' "$GHCR_USER" "$GHCR_TOKEN" | ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes -o BatchMode=yes \
                -o ConnectTimeout=20 -o ServerAliveInterval=30 -o StrictHostKeyChecking=yes \
                -o UserKnownHostsFile=ops/ops/ci/hostdzire_known_hosts \
                "$DEPLOY_USER@$DEPLOY_HOST" "deploy $APP $GIT_SHA $IMAGE"
            ''')
            if (code == 20) { error 'BLOCKED by a safety check on HostDzire. Nothing changed.' }
            if (code == 30) { error 'The release failed its checks. HostDzire restored the previous state.' }
            if (code != 0) { error "The release ended with code ${code}. Check HostDzire now." }
          }
        }
      }
      post { always { cleanWs() } }
    }

    stage('Verify public address') {
      when { expression { params.DEPLOY && params.VERIFY_PUBLIC } }
      agent { label 'docker' }
      steps {
        retry(3) {
          sleep 5
          sh 'curl -fsS -m 20 -o /dev/null -w "%{http_code} %{url_effective}\\n" "$PUBLIC_URL"'
        }
      }
    }
  }
}
