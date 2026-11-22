cmake_minimum_required(VERSION 3.8)
project(hector_mapping)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_CXX_STANDARD 17)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(rclcpp REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(std_srvs REQUIRED)
find_package(visualization_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(message_filters REQUIRED)
find_package(laser_geometry REQUIRED)
find_package(Eigen3 REQUIRED)

# Fields are snake_case: rosidl rejects the upstream camelCase names.
rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/HectorDebugInfo.msg"
  "msg/HectorIterData.msg"
  "srv/ResetMapping.srv"
  DEPENDENCIES geometry_msgs
)
rosidl_get_typesupport_target(cpp_typesupport_target ${PROJECT_NAME} rosidl_typesupport_cpp)

# rosidl_generate_interfaces already owns a target called ${PROJECT_NAME}, so the
# executable target gets another name and OUTPUT_NAME restores the upstream one.
add_executable(hector_mapping_node
  src/HectorMappingRos.cpp
  src/main.cpp
  src/PoseInfoContainer.cpp
)
set_target_properties(hector_mapping_node PROPERTIES OUTPUT_NAME hector_mapping)

target_include_directories(hector_mapping_node PRIVATE
  include/hector_slam_lib
  src
)
ament_target_dependencies(hector_mapping_node
  rclcpp geometry_msgs nav_msgs sensor_msgs std_msgs std_srvs visualization_msgs
  tf2 tf2_ros message_filters laser_geometry
)
target_link_libraries(hector_mapping_node
  "${cpp_typesupport_target}"
  Eigen3::Eigen
)

install(TARGETS hector_mapping_node
  DESTINATION lib/${PROJECT_NAME})

ament_package()
