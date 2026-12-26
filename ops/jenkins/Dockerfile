# The three images of the Jenkins server. Built on that server by docker compose; never on HostDzire.

FROM jenkins/jenkins:2.580.3-lts-jdk21 AS controller
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml jobs.groovy /opt/school-erp/
ENV CASC_JENKINS_CONFIG=/opt/school-erp/casc.yaml \
    JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx1g"

# Reaches HostDzire. No Docker access.
FROM jenkins/ssh-agent:9.11.0-jdk21 AS release-agent
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git openssh-client python3 \
    && rm -rf /var/lib/apt/lists/*

# Builds, tests and QA. Uses the host's Docker, which makes it equal to root on the Jenkins server.
FROM release-agent AS docker-agent
ARG DOCKER_GID
COPY --from=docker:29.10.2-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29.10.2-cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid "${DOCKER_GID:?set DOCKER_GID}" --non-unique hostdocker \
    && usermod -aG hostdocker jenkins
