// The ten jobs. Applied at every start by casc.yaml on the dedicated server; on the shared
// EaseMySeat Jenkins the same definitions are created once (see EASEMYSEAT-SETUP.md). Parameters and schedules repeat what the
// Jenkinsfiles declare, because Jenkins learns those only after a job's first run.

def repo = 'https://github.com/neelcortex-abhyant/eSchool-SaasAdminPanel'
def people = { String key -> (System.getenv(key) ?: '').split(',').collect { it.trim() }.findAll { it } }
def encrypted = { String name ->
  def text = new File("${System.getenv('SECRETS') ?: '/run/secrets'}/${name}").text
  hudson.util.Secret.fromString(name.endsWith('_key') ? text : text.trim()).encryptedValue
}

// Branches only. Pull requests from forks are never built.
multibranchPipelineJob('School-ERP-Pipeline') {
  description('Every push: Backend-CI, Frontend-CI and scans. On main also images and QA.')
  branchSources {
    branchSource {
      source {
        github {
          id('school-erp')
          repoOwner('neelcortex-abhyant')
          repository('eSchool-SaasAdminPanel')
          configuredByUrl(true)
          repositoryUrl(repo)
          credentialsId('github-app-school-erp')
          traits { gitHubBranchDiscovery { strategyId(3) } }
        }
      }
    }
  }
  factory { workflowBranchProjectFactory { scriptPath('Jenkinsfile') } }
  // Finds commits whose webhook was missed.
  triggers { periodicFolderTrigger { interval('30m') } }
  orphanedItemStrategy { discardOldItems { daysToKeep(14) } }
}

def job = { String path, String file, String text, Closure parts = {} ->
  pipelineJob(path) {
    description(text)
    parts.delegate = delegate
    parts.resolveStrategy = Closure.DELEGATE_FIRST
    parts()
    definition {
      cpsScm {
        lightweight(true)
        scriptPath("ops/jenkins/pipelines/${file}.Jenkinsfile")
        scm {
          git {
            remote { url("${repo}.git"); credentials('github-app-school-erp') }
            branch('main')
          }
        }
      }
    }
  }
}

job('Backend-CI', 'backend-ci', 'Lint, offline tests, migrations and tests on PostgreSQL 18.') {
  parameters { stringParam('GIT_SHA', '', 'Full commit SHA to test') }
}
job('Frontend-CI', 'frontend-ci', 'Lint report, type check, tests and production build.') {
  parameters { stringParam('GIT_SHA', '', 'Full commit SHA to test') }
}

// The student web is a separate repository with its own Jenkinsfile at its root. Its last green
// build's student-web.properties joins the release record in School-ERP-Pipeline.
pipelineJob('Student-Web-Pipeline') {
  description('Student web checks, image build and registry push by digest.')
  definition {
    cpsScm {
      lightweight(true)
      scriptPath('Jenkinsfile')
      scm {
        git {
          remote {
            url('https://github.com/neelcortex-abhyant/eSchool-SaasStudentWebCode.git')
            credentials('github-app-school-erp')
          }
          branch('main')
        }
      }
    }
  }
}
job('Deploy-QA', 'deploy-qa', 'The published images with an empty database and made-up data, on this server.') {
  parameters {
    stringParam('GIT_SHA', '', 'Full commit SHA')
    stringParam('BACKEND_IMAGE', '', 'Backend image with @sha256 digest')
    stringParam('FRONTEND_IMAGE', '', 'Frontend image with @sha256 digest')
    stringParam('STUDENT_SHA', '', 'Student-web image commit SHA')
    stringParam('STUDENT_IMAGE', '', 'Student-web image with @sha256 digest')
  }
}

// Production credentials exist only in this folder; jobs outside it cannot use them.
folder('Release') {
  description('Everything that touches production. Release approvers can start jobs here.')
  properties {
    authorizationMatrix {
      inheritanceStrategy { nonInheriting() }
      entries {
        people('RELEASE_APPROVERS').each { person ->
          user { name(person); permissions(['Job/Read', 'Job/Build', 'Job/Cancel']) }
        }
        (people('DATABASE_APPROVERS') - people('RELEASE_APPROVERS')).each { person ->
          user { name(person); permissions(['Job/Read']) }
        }
      }
    }
  }
  // Job DSL has no command for folder credentials. The values are encrypted before they are written.
  configure { node ->
    node / 'properties' / 'com.cloudbees.hudson.plugins.folder.properties.FolderCredentialsProvider_-FolderCredentialsProperty' {
      domainCredentialsMap(class: 'hudson.util.CopyOnWriteMap$Hash') {
        entry {
          'com.cloudbees.plugins.credentials.domains.Domain' { specifications() }
          'java.util.concurrent.CopyOnWriteArrayList' {
            'com.cloudbees.jenkins.plugins.sshcredentials.impl.BasicSSHUserPrivateKey' {
              id('hostdzire-deploy-ssh')
              delegate.description('Can only run the release wrapper on HostDzire')
              username(System.getenv('DEPLOY_USER'))
              usernameSecret(false)
              privateKeySource(class: 'com.cloudbees.jenkins.plugins.sshcredentials.impl.BasicSSHUserPrivateKey$DirectEntryPrivateKeySource') {
                privateKey(encrypted('hostdzire_deploy_key'))
              }
            }
            'com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl' {
              id('live-smoke-account')
              delegate.description('School ERP account for checks after a release')
              username(System.getenv('SMOKE_EMAIL'))
              password(encrypted('smoke_password'))
              usernameSecret(false)
            }
          }
        }
      }
    }
  }
}

job('Release/Deploy-Production', 'deploy-production', 'Releases a commit that passed School-ERP-Pipeline on main. Needs approval.') {
  parameters {
    stringParam('GIT_SHA', '', 'Full commit SHA to release')
    stringParam('PIPELINE_BUILD', '', 'School-ERP-Pipeline build number on main. Empty: the latest successful one')
  }
}
job('Release/Database-Migration', 'database-migration', 'Shows pending migrations. Applies them only from Deploy-Production, with a database approver.') {
  parameters {
    stringParam('GIT_SHA', '', 'Full commit SHA')
    stringParam('BACKEND_IMAGE', '', 'Backend image with @sha256 digest')
    booleanParam('APPLY', false, 'Only honoured when Deploy-Production starts this job')
  }
}
job('Release/Rollback', 'rollback', 'Previous backend and frontend together. Never touches the database.') {
  parameters { stringParam('REASON', '', 'Why (kept in the build history)') }
}
job('Release/Health-Monitoring', 'health-monitoring', 'Public address and server readings, every 5 minutes.') {
  properties { pipelineTriggers { triggers { cron { spec('H/5 * * * *') } } } }
}
job('Release/Backup-Verification', 'backup-verification', 'Restores the newest backup into a throwaway database, daily.') {
  properties { pipelineTriggers { triggers { cron { spec('TZ=UTC\n45 3 * * *') } } } }
}

listView('School ERP') {
  description('All ten jobs')
  recurse(true)
  jobs {
    names('School-ERP-Pipeline', 'Backend-CI', 'Frontend-CI', 'Student-Web-Pipeline', 'Deploy-QA', 'Release/Deploy-Production',
      'Release/Database-Migration', 'Release/Rollback', 'Release/Health-Monitoring', 'Release/Backup-Verification')
  }
  columns { status(); weather(); name(); lastSuccess(); lastFailure(); lastDuration(); buildButton() }
}
