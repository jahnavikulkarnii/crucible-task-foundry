FROM local/py312-base:latest
COPY ca-bundle.crt /usr/local/share/ccr-ca.crt
RUN mkdir -p /usr/local/bin && ln -sf /usr/bin/python3.12 /usr/local/bin/python3 && ln -sf /usr/bin/python3.12 /usr/local/bin/python && rm -f /etc/pip.conf /root/.config/pip/pip.conf
ENV HTTPS_PROXY=http://172.17.0.1:3128 https_proxy=http://172.17.0.1:3128 SSL_CERT_FILE=/usr/local/share/ccr-ca.crt PIP_CERT=/usr/local/share/ccr-ca.crt GIT_SSL_CAINFO=/usr/local/share/ccr-ca.crt REQUESTS_CA_BUNDLE=/usr/local/share/ccr-ca.crt PIP_BREAK_SYSTEM_PACKAGES=1
RUN mkdir -p /tmp /var/tmp /root /home /run /var/lib/apt/lists && chmod 1777 /tmp /var/tmp
ENV PIP_IGNORE_INSTALLED=1
