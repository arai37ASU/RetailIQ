# One image for every cluster container: Spark, plus the HDFS half of Hadoop.
# Hadoop's own image exists for Intel only. This one also runs on Apple chips.
FROM apache/spark:4.2.1-scala2.13-java17-python3-ubuntu

USER root
# The same version as the Hadoop client inside this Spark release.
ENV HADOOP_VERSION=3.5.0
ENV HADOOP_SHA512=04ab94496cc00c8b7a28d03f6308eff8d2a4e7f37a9da5e8e086e4d6fc990e7a94d661908f6a6136039536efb362614b8aecdef185b5fb8ed588f0b152c7aa16

# Only the HDFS parts are kept. Older releases move from the first address to the second.
RUN set -eu; file="hadoop-${HADOOP_VERSION}.tar.gz"; path="hadoop/common/hadoop-${HADOOP_VERSION}/${file}"; \
    curl -fsSL -o "/tmp/${file}" "https://dlcdn.apache.org/${path}" \
      || curl -fsSL -o "/tmp/${file}" "https://archive.apache.org/dist/${path}"; \
    echo "${HADOOP_SHA512}  /tmp/${file}" | sha512sum -c -; \
    mkdir -p /opt/hadoop; \
    tar -xzf "/tmp/${file}" -C /opt/hadoop --strip-components=1 \
      "hadoop-${HADOOP_VERSION}/bin" "hadoop-${HADOOP_VERSION}/etc" "hadoop-${HADOOP_VERSION}/libexec" \
      "hadoop-${HADOOP_VERSION}/share/hadoop/common" "hadoop-${HADOOP_VERSION}/share/hadoop/hdfs"; \
    rm "/tmp/${file}"; \
    mkdir -p /hadoop/name /hadoop/data /opt/spark/logs /opt/spark/work; \
    chown -R spark:spark /hadoop /opt/spark/logs /opt/spark/work

# Spark's own master runs the jobs, not YARN, but Hadoop's scripts stop if these are missing.
RUN mkdir -p /opt/hadoop/share/hadoop/yarn /opt/hadoop/share/hadoop/mapreduce /opt/hadoop/logs \
    && chown spark:spark /opt/hadoop/logs

ENV HADOOP_HOME=/opt/hadoop HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop \
    PATH=/opt/hadoop/bin:/opt/spark/bin:/opt/spark/sbin:$PATH

COPY cluster/core-site.xml cluster/hdfs-site.xml /opt/hadoop/etc/hadoop/
COPY cluster/spark-defaults.conf /opt/spark/conf/
COPY cluster/start.sh /usr/local/bin/start-role

USER spark
ENTRYPOINT ["sh", "/usr/local/bin/start-role"]
