#!/bin/sh
# Start one part of the cluster: start-role namenode|master|worker|driver
set -eu

case "$1" in
namenode)
  export HDFS_NAMENODE_OPTS="-Xmx160m -XX:+UseSerialGC"
  if [ ! -d /hadoop/name/current ]; then
    hdfs namenode -format -nonInteractive
  fi
  exec hdfs namenode
  ;;
master)
  exec spark-class org.apache.spark.deploy.master.Master --host spark-master
  ;;
worker)
  # A DataNode and a Spark worker side by side, as on a real Hadoop node. Spark can
  # then run a task in the container that already holds the data.
  export HDFS_DATANODE_OPTS="-Xmx112m -XX:+UseSerialGC"
  hdfs datanode &
  datanode=$!
  spark-class org.apache.spark.deploy.worker.Worker \
    --host "$(hostname)" --cores 2 --memory 1g spark://spark-master:7077 &
  worker=$!
  trap 'kill $datanode $worker 2>/dev/null; wait' TERM INT
  # If either one dies, stop the container instead of running half a node.
  while kill -0 $datanode 2>/dev/null && kill -0 $worker 2>/dev/null; do sleep 2; done
  kill $datanode $worker 2>/dev/null || true
  exit 1
  ;;
driver)
  # Spark Connect: the driver runs here, and jobs reach it over the network. The
  # programs that send jobs need only a small Python package, not Java or Spark.
  export SPARK_NO_DAEMONIZE=1
  exec start-connect-server.sh
  ;;
*)
  echo "unknown role: $1" >&2
  exit 2
  ;;
esac
