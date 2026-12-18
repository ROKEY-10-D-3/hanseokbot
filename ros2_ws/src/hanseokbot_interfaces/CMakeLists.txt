cmake_minimum_required(VERSION 3.8)
project(hanseokbot_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(builtin_interfaces REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/RobotStatus.msg"
  "srv/AdminCommand.srv"
  "action/WriteJob.action"
  DEPENDENCIES builtin_interfaces
)

ament_package()
