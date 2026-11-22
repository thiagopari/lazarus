//=================================================================================================
// Copyright (c) 2011, Stefan Kohlbrecher, TU Darmstadt
// All rights reserved.

// Redistribution and use in source and binary forms, with or without
// modification, are permitted provided that the following conditions are met:
//     * Redistributions of source code must retain the above copyright
//       notice, this list of conditions and the following disclaimer.
//     * Redistributions in binary form must reproduce the above copyright
//       notice, this list of conditions and the following disclaimer in the
//       documentation and/or other materials provided with the distribution.
//     * Neither the name of the Simulation, Systems Optimization and Robotics
//       group, TU Darmstadt nor the names of its contributors may be used to
//       endorse or promote products derived from this software without
//       specific prior written permission.

// THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
// ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
// WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
// DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER BE LIABLE FOR ANY
// DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
// (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
// LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
// ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
// (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
// SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
//=================================================================================================

#include "HectorMappingRos.h"

#include "map/GridMap.h"

#include <cstring>
#include <chrono>
#include <functional>

#include <tf2/LinearMath/Matrix3x3.h>
#include <tf2/time.h>
#include <tf2_ros/create_timer_ros.h>

#include "sensor_msgs/point_cloud2_iterator.hpp"

#include "HectorDrawings.h"
#include "HectorDebugInfoProvider.h"
#include "HectorMapMutex.h"

using std::placeholders::_1;
using std::placeholders::_2;

namespace
{
// tf::StampedTransform equivalent of a TransformStamped
tf2::Transform toTf(const geometry_msgs::msg::Transform& t)
{
  tf2::Transform out;
  out.setOrigin(tf2::Vector3(t.translation.x, t.translation.y, t.translation.z));
  out.setRotation(tf2::Quaternion(t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w));
  return out;
}

geometry_msgs::msg::TransformStamped toMsg(const tf2::Transform& t, const rclcpp::Time& stamp,
                                           const std::string& frame_id, const std::string& child_frame_id)
{
  geometry_msgs::msg::TransformStamped m;
  m.header.stamp = stamp;
  m.header.frame_id = frame_id;
  m.child_frame_id = child_frame_id;
  m.transform.translation.x = t.getOrigin().x();
  m.transform.translation.y = t.getOrigin().y();
  m.transform.translation.z = t.getOrigin().z();
  const tf2::Quaternion q = t.getRotation();
  m.transform.rotation.x = q.x();
  m.transform.rotation.y = q.y();
  m.transform.rotation.z = q.z();
  m.transform.rotation.w = q.w();
  return m;
}

// laser_geometry only emits PointCloud2; /slam_cloud stays a PointCloud (ROS 1 channels:
// "intensities" and "index").
void pointCloud2ToPointCloud(const sensor_msgs::msg::PointCloud2& in, sensor_msgs::msg::PointCloud& out)
{
  out.header = in.header;
  const size_t n = static_cast<size_t>(in.width) * in.height;
  out.points.resize(n);
  out.channels.clear();

  sensor_msgs::PointCloud2ConstIterator<float> ix(in, "x"), iy(in, "y"), iz(in, "z");
  for (size_t i = 0; i < n; ++i, ++ix, ++iy, ++iz)
  {
    out.points[i].x = *ix;
    out.points[i].y = *iy;
    out.points[i].z = *iz;
  }

  for (const auto& f : in.fields)
  {
    if (f.name == "intensity")
    {
      sensor_msgs::msg::ChannelFloat32 ch;
      ch.name = "intensities";
      ch.values.resize(n);
      sensor_msgs::PointCloud2ConstIterator<float> it(in, "intensity");
      for (size_t i = 0; i < n; ++i, ++it) ch.values[i] = *it;
      out.channels.push_back(ch);
    }
    else if (f.name == "index")
    {
      sensor_msgs::msg::ChannelFloat32 ch;
      ch.name = "index";
      ch.values.resize(n);
      sensor_msgs::PointCloud2ConstIterator<int32_t> it(in, "index");
      for (size_t i = 0; i < n; ++i, ++it) ch.values[i] = static_cast<float>(*it);
      out.channels.push_back(ch);
    }
  }
}
}  // namespace

HectorMappingRos::HectorMappingRos()
  : rclcpp::Node("hector_mapping")
  , debugInfoProvider(0)
  , hectorDrawings(0)
  , lastGetMapUpdateIndex(-100)
  , tfB_(nullptr)
  , lastMapPublishTime(0, 0, RCL_ROS_TIME)
  , lastScanTime(0, 0, RCL_ROS_TIME)
  , initial_pose_set_(false)
  , pause_scan_processing_(false)
{
  std::string mapTopic_ = "map";

  // ROS 1: private_nh_.param(name, var, default). Same names and defaults.
  p_pub_drawings = this->declare_parameter("pub_drawings", false);
  p_pub_debug_output_ = this->declare_parameter("pub_debug_output", false);
  p_pub_map_odom_transform_ = this->declare_parameter("pub_map_odom_transform", true);
  p_pub_odometry_ = this->declare_parameter("pub_odometry", false);
  p_advertise_map_service_ = this->declare_parameter("advertise_map_service", true);
  p_scan_subscriber_queue_size_ = this->declare_parameter("scan_subscriber_queue_size", 5);

  p_map_resolution_ = this->declare_parameter("map_resolution", 0.025);
  p_map_size_ = this->declare_parameter("map_size", 1024);
  p_map_start_x_ = this->declare_parameter("map_start_x", 0.5);
  p_map_start_y_ = this->declare_parameter("map_start_y", 0.5);
  p_map_multi_res_levels_ = this->declare_parameter("map_multi_res_levels", 3);

  p_update_factor_free_ = this->declare_parameter("update_factor_free", 0.4);
  p_update_factor_occupied_ = this->declare_parameter("update_factor_occupied", 0.9);

  p_map_update_distance_threshold_ = this->declare_parameter("map_update_distance_thresh", 0.4);
  p_map_update_angle_threshold_ = this->declare_parameter("map_update_angle_thresh", 0.9);

  p_scan_topic_ = this->declare_parameter("scan_topic", std::string("scan"));
  p_sys_msg_topic_ = this->declare_parameter("sys_msg_topic", std::string("syscommand"));
  p_pose_update_topic_ = this->declare_parameter("pose_update_topic", std::string("poseupdate"));

  p_use_tf_scan_transformation_ = this->declare_parameter("use_tf_scan_transformation", true);
  p_use_tf_pose_start_estimate_ = this->declare_parameter("use_tf_pose_start_estimate", false);
  p_map_with_known_poses_ = this->declare_parameter("map_with_known_poses", false);

  p_base_frame_ = this->declare_parameter("base_frame", std::string("base_link"));
  p_map_frame_ = this->declare_parameter("map_frame", std::string("map"));
  p_odom_frame_ = this->declare_parameter("odom_frame", std::string("odom"));

  p_pub_map_scanmatch_transform_ = this->declare_parameter("pub_map_scanmatch_transform", true);
  p_tf_map_scanmatch_transform_frame_name_ = this->declare_parameter("tf_map_scanmatch_transform_frame_name", std::string("scanmatcher_frame"));

  p_timing_output_ = this->declare_parameter("output_timing", false);

  p_map_pub_period_ = this->declare_parameter("map_pub_period", 2.0);

  double tmp = 0.0;
  tmp = this->declare_parameter("laser_min_dist", 0.4);
  p_sqr_laser_min_dist_ = static_cast<float>(tmp*tmp);

  tmp = this->declare_parameter("laser_max_dist", 30.0);
  p_sqr_laser_max_dist_ = static_cast<float>(tmp*tmp);

  tmp = this->declare_parameter("laser_z_min_value", -1.0);
  p_laser_z_min_value_ = static_cast<float>(tmp);

  tmp = this->declare_parameter("laser_z_max_value", 1.0);
  p_laser_z_max_value_ = static_cast<float>(tmp);

  if (p_pub_drawings)
  {
    RCLCPP_INFO(get_logger(), "HectorSM publishing debug drawings");
    hectorDrawings = new HectorDrawings(*this);
  }

  if(p_pub_debug_output_)
  {
    RCLCPP_INFO(get_logger(), "HectorSM publishing debug info");
    debugInfoProvider = new HectorDebugInfoProvider(*this);
  }

  if(p_pub_odometry_)
  {
    odometryPublisher_ = this->create_publisher<nav_msgs::msg::Odometry>("scanmatch_odom", 50);
  }

  slamProcessor = new hectorslam::HectorSlamProcessor(static_cast<float>(p_map_resolution_), p_map_size_, p_map_size_, Eigen::Vector2f(p_map_start_x_, p_map_start_y_), p_map_multi_res_levels_, hectorDrawings, debugInfoProvider);
  slamProcessor->setUpdateFactorFree(p_update_factor_free_);
  slamProcessor->setUpdateFactorOccupied(p_update_factor_occupied_);
  slamProcessor->setMapUpdateMinDistDiff(p_map_update_distance_threshold_);
  slamProcessor->setMapUpdateMinAngleDiff(p_map_update_angle_threshold_);

  int mapLevels = slamProcessor->getMapLevels();
  mapLevels = 1;

  for (int i = 0; i < mapLevels; ++i)
  {
    mapPubContainer.push_back(MapPublisherContainer());
    slamProcessor->addMapMutex(i, new HectorMapMutex());

    std::string mapTopicStr(mapTopic_);

    if (i != 0)
    {
      mapTopicStr.append("_" + std::to_string(i));
    }

    std::string mapMetaTopicStr(mapTopicStr);
    mapMetaTopicStr.append("_metadata");

    MapPublisherContainer& tmp = mapPubContainer[i];
    // ROS 1: advertise(topic, 1, latched=true)
    tmp.mapPublisher_ = this->create_publisher<nav_msgs::msg::OccupancyGrid>(mapTopicStr, rclcpp::QoS(1).transient_local());
    tmp.mapMetadataPublisher_ = this->create_publisher<nav_msgs::msg::MapMetaData>(mapMetaTopicStr, rclcpp::QoS(1).transient_local());

    if ( (i == 0) && p_advertise_map_service_)
    {
      tmp.dynamicMapServiceServer_ = this->create_service<nav_msgs::srv::GetMap>("dynamic_map", std::bind(&HectorMappingRos::mapCallback, this, _1, _2));
    }

    setServiceGetMapData(tmp.map_, slamProcessor->getGridMap(i));

    if ( i== 0){
      mapPubContainer[i].mapMetadataPublisher_->publish(mapPubContainer[i].map_.map.info);
    }
  }

  // Initialize services
  reset_map_service_ = this->create_service<std_srvs::srv::Trigger>("reset_map", std::bind(&HectorMappingRos::resetMapCallback, this, _1, _2));
  restart_hector_service_ = this->create_service<hector_mapping::srv::ResetMapping>("restart_mapping_with_new_pose", std::bind(&HectorMappingRos::restartHectorCallback, this, _1, _2));
  toggle_scan_processing_service_ = this->create_service<std_srvs::srv::SetBool>("pause_mapping", std::bind(&HectorMappingRos::pauseMapCallback, this, _1, _2));

  RCLCPP_INFO(get_logger(), "HectorSM p_base_frame_: %s", p_base_frame_.c_str());
  RCLCPP_INFO(get_logger(), "HectorSM p_map_frame_: %s", p_map_frame_.c_str());
  RCLCPP_INFO(get_logger(), "HectorSM p_odom_frame_: %s", p_odom_frame_.c_str());
  RCLCPP_INFO(get_logger(), "HectorSM p_scan_topic_: %s", p_scan_topic_.c_str());
  RCLCPP_INFO(get_logger(), "HectorSM p_use_tf_scan_transformation_: %s", p_use_tf_scan_transformation_ ? ("true") : ("false"));
  RCLCPP_INFO(get_logger(), "HectorSM p_pub_map_odom_transform_: %s", p_pub_map_odom_transform_ ? ("true") : ("false"));
  RCLCPP_INFO(get_logger(), "HectorSM p_scan_subscriber_queue_size_: %d", p_scan_subscriber_queue_size_);
  RCLCPP_INFO(get_logger(), "HectorSM p_map_pub_period_: %f", p_map_pub_period_);
  RCLCPP_INFO(get_logger(), "HectorSM p_update_factor_free_: %f", p_update_factor_free_);
  RCLCPP_INFO(get_logger(), "HectorSM p_update_factor_occupied_: %f", p_update_factor_occupied_);
  RCLCPP_INFO(get_logger(), "HectorSM p_map_update_distance_threshold_: %f ", p_map_update_distance_threshold_);
  RCLCPP_INFO(get_logger(), "HectorSM p_map_update_angle_threshold_: %f", p_map_update_angle_threshold_);
  RCLCPP_INFO(get_logger(), "HectorSM p_laser_z_min_value_: %f", p_laser_z_min_value_);
  RCLCPP_INFO(get_logger(), "HectorSM p_laser_z_max_value_: %f", p_laser_z_max_value_);

  // ROS 1 subscribes with a queue of N and TCP reliable; scans are sensor data in ROS 2.
  scanSubscriber_ = this->create_subscription<sensor_msgs::msg::LaserScan>(
      p_scan_topic_, rclcpp::SensorDataQoS().keep_last(p_scan_subscriber_queue_size_),
      [this](const sensor_msgs::msg::LaserScan& scan) { this->scanCallback(scan); });
  sysMsgSubscriber_ = this->create_subscription<std_msgs::msg::String>(
      p_sys_msg_topic_, rclcpp::QoS(2),
      [this](const std_msgs::msg::String& msg) { this->sysMsgCallback(msg); });

  poseUpdatePublisher_ = this->create_publisher<geometry_msgs::msg::PoseWithCovarianceStamped>(p_pose_update_topic_, rclcpp::QoS(1));
  posePublisher_ = this->create_publisher<geometry_msgs::msg::PoseStamped>("slam_out_pose", rclcpp::QoS(1));

  scan_point_cloud_publisher_ = this->create_publisher<sensor_msgs::msg::PointCloud>("slam_cloud", rclcpp::QoS(1));

  tfB_ = std::make_unique<tf2_ros::TransformBroadcaster>(this);

  // tf::TransformListener keeps 10 s of history, as tf2_ros::Buffer does by default.
  // spin_thread=true: dedicated thread feeds the buffer, so canTransform(timeout) can block.
  tf_buffer_ = std::make_shared<tf2_ros::Buffer>(this->get_clock());
  tf_ = std::make_shared<tf2_ros::TransformListener>(*tf_buffer_, this, true);

  initial_pose_sub_ = std::make_shared<message_filters::Subscriber<geometry_msgs::msg::PoseWithCovarianceStamped>>(
      this, "initialpose", rmw_qos_profile_default);
  initial_pose_filter_ = std::make_shared<tf2_ros::MessageFilter<geometry_msgs::msg::PoseWithCovarianceStamped>>(
      *initial_pose_sub_, *tf_buffer_, p_map_frame_, 2,
      this->get_node_logging_interface(), this->get_node_clock_interface());
  initial_pose_filter_->registerCallback(
      std::bind(&HectorMappingRos::initialPoseCallback, this, _1));

  map_to_odom_.setIdentity();

  // ROS 1 ran publishMapLoop in its own thread. Here: a timer in its own callback group,
  // so it runs next to the scan callbacks on a MultiThreadedExecutor.
  map_publish_group_ = this->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive);
  // First iteration happens at start-up, like the ROS 1 loop.
  publishMapLoop();
  map_publish_timer_ = rclcpp::create_timer(
      this, this->get_clock(), rclcpp::Duration::from_seconds(p_map_pub_period_),
      std::bind(&HectorMappingRos::publishMapLoop, this), map_publish_group_);
}

HectorMappingRos::~HectorMappingRos()
{
  delete slamProcessor;

  if (hectorDrawings)
    delete hectorDrawings;

  if (debugInfoProvider)
    delete debugInfoProvider;
}

void HectorMappingRos::scanCallback(const sensor_msgs::msg::LaserScan& scan)
{
  if (pause_scan_processing_)
  {
    return;
  }

  if (hectorDrawings)
  {
    hectorDrawings->setTime(rclcpp::Time(scan.header.stamp));
  }

  const rclcpp::Time scan_stamp(scan.header.stamp);

  auto start_time = std::chrono::steady_clock::now();
  if (!p_use_tf_scan_transformation_)
  {
    // If we are not using the tf tree to find the transform between the base frame and laser frame,
    // then just convert the laser scan to our data container and process the update based on our last
    // pose estimate
    this->rosLaserScanToDataContainer(scan, laserScanContainer, slamProcessor->getScaleToMap());
    slamProcessor->update(laserScanContainer, slamProcessor->getLastScanMatchPose());
  }
  else
  {
    // If we are using the tf tree to find the transform between the base frame and laser frame,
    // let's get that transform
    const rclcpp::Duration dur = rclcpp::Duration::from_seconds(0.5);
    tf2::Transform laser_transform;
    bool have_transform = false;
    try
    {
      have_transform = tf_buffer_->canTransform(p_base_frame_, scan.header.frame_id, scan_stamp, dur);
      if (have_transform)
      {
        laser_transform = toTf(tf_buffer_->lookupTransform(p_base_frame_, scan.header.frame_id, scan_stamp).transform);
      }
    }
    catch (const tf2::TransformException&)
    {
      have_transform = false;
    }
    if (!have_transform)
    {
      RCLCPP_INFO(get_logger(), "lookupTransform %s to %s timed out. Could not transform laser scan into base_frame.", p_base_frame_.c_str(), scan.header.frame_id.c_str());
      return;
    }

    // Convert the laser scan to point cloud
    sensor_msgs::msg::PointCloud2 cloud2;
    projector_.projectLaser(scan, cloud2, 30.0);
    pointCloud2ToPointCloud(cloud2, laser_point_cloud_);

    // Publish the point cloud if there are any subscribers
    if (scan_point_cloud_publisher_->get_subscription_count() > 0)
    {
      scan_point_cloud_publisher_->publish(laser_point_cloud_);
    }

    // Convert the point cloud to our data container
    this->rosPointCloudToDataContainer(laser_point_cloud_, laser_transform, laserScanContainer, slamProcessor->getScaleToMap());

    // Now let's choose the initial pose estimate for our slam process update
    Eigen::Vector3f start_estimate(Eigen::Vector3f::Zero());
    if (initial_pose_set_)
    {
      // User has requested a pose reset
      initial_pose_set_ = false;
      start_estimate = initial_pose_;
    }
    else if (p_use_tf_pose_start_estimate_)
    {
      // Initial pose estimate comes from the tf tree
      try
      {
        tf_buffer_->canTransform(p_map_frame_, p_base_frame_, scan_stamp, rclcpp::Duration::from_seconds(0.5));
        const tf2::Transform stamped_pose = toTf(tf_buffer_->lookupTransform(p_map_frame_, p_base_frame_, scan_stamp).transform);

        const double yaw = util::tfGetYaw(stamped_pose.getRotation());
        start_estimate = Eigen::Vector3f(stamped_pose.getOrigin().getX(), stamped_pose.getOrigin().getY(), yaw);
      }
      catch(const tf2::TransformException&)
      {
        RCLCPP_ERROR(get_logger(), "Transform from %s to %s failed\n", p_map_frame_.c_str(), p_base_frame_.c_str());
        start_estimate = slamProcessor->getLastScanMatchPose();
      }
    }
    else
    {
      // If none of the above, the initial pose is simply the last estimated pose
      start_estimate = slamProcessor->getLastScanMatchPose();
    }

    // If "p_map_with_known_poses_" is enabled, we assume that start_estimate is precise and doesn't need to be refined
    if (p_map_with_known_poses_)
    {
      slamProcessor->update(laserScanContainer, start_estimate, true);
    }
    else
    {
      slamProcessor->update(laserScanContainer, start_estimate);
    }
  }

  // If the debug flag "p_timing_output_" is enabled, print how long this last iteration took
  if (p_timing_output_)
  {
    std::chrono::duration<double> duration = std::chrono::steady_clock::now() - start_time;
    RCLCPP_INFO(get_logger(), "HectorSLAM Iter took: %f milliseconds", duration.count()*1000.0f );
  }

  // If we're just building a map with known poses, we're finished now. Code below this point publishes the localization results.
  if (p_map_with_known_poses_)
  {
    return;
  }

  poseInfoContainer_.update(slamProcessor->getLastScanMatchPose(), slamProcessor->getLastScanMatchCovariance(), scan_stamp, p_map_frame_);

  // Publish pose with and without covariances
  poseUpdatePublisher_->publish(poseInfoContainer_.getPoseWithCovarianceStamped());
  posePublisher_->publish(poseInfoContainer_.getPoseStamped());

  // Publish odometry if enabled
  if(p_pub_odometry_)
  {
    nav_msgs::msg::Odometry tmp;
    tmp.pose = poseInfoContainer_.getPoseWithCovarianceStamped().pose;

    tmp.header = poseInfoContainer_.getPoseWithCovarianceStamped().header;
    tmp.child_frame_id = p_base_frame_;
    odometryPublisher_->publish(tmp);
  }

  // Publish the map->odom transform if enabled
  if (p_pub_map_odom_transform_)
  {
    tf2::Transform odom_to_base;
    try
    {
      tf_buffer_->canTransform(p_odom_frame_, p_base_frame_, scan_stamp, rclcpp::Duration::from_seconds(0.5));
      odom_to_base = toTf(tf_buffer_->lookupTransform(p_odom_frame_, p_base_frame_, scan_stamp).transform);
    }
    catch(const tf2::TransformException& e)
    {
      RCLCPP_ERROR(get_logger(), "Transform failed during publishing of map_odom transform: %s",e.what());
      odom_to_base.setIdentity();
    }
    map_to_odom_ = tf2::Transform(poseInfoContainer_.getTfTransform() * odom_to_base.inverse());
    tfB_->sendTransform(toMsg(map_to_odom_, scan_stamp, p_map_frame_, p_odom_frame_));
  }

  // Publish the transform from map to estimated pose (if enabled)
  if (p_pub_map_scanmatch_transform_)
  {
    tfB_->sendTransform(toMsg(poseInfoContainer_.getTfTransform(), scan_stamp, p_map_frame_, p_tf_map_scanmatch_transform_frame_name_));
  }
}

void HectorMappingRos::sysMsgCallback(const std_msgs::msg::String& string)
{
  RCLCPP_INFO(get_logger(), "HectorSM sysMsgCallback, msg contents: %s", string.data.c_str());

  if (string.data == "reset")
  {
    RCLCPP_INFO(get_logger(), "HectorSM reset");
    slamProcessor->reset();
  }
}

void HectorMappingRos::mapCallback(const nav_msgs::srv::GetMap::Request::SharedPtr,
                                   nav_msgs::srv::GetMap::Response::SharedPtr res)
{
  RCLCPP_INFO(get_logger(), "HectorSM Map service called");
  *res = mapPubContainer[0].map_;
}

void HectorMappingRos::resetMapCallback(const std_srvs::srv::Trigger::Request::SharedPtr,
                                        std_srvs::srv::Trigger::Response::SharedPtr)
{
  RCLCPP_INFO(get_logger(), "HectorSM Reset map service called");
  slamProcessor->reset();
  // Upstream quirk kept: res->success is never set (stays false).
}

void HectorMappingRos::restartHectorCallback(const hector_mapping::srv::ResetMapping::Request::SharedPtr req,
                                             hector_mapping::srv::ResetMapping::Response::SharedPtr)
{
  // Reset map
  RCLCPP_INFO(get_logger(), "HectorSM Reset map");
  slamProcessor->reset();

  // Reset pose
  this->resetPose(req->initial_pose);

  // Unpause node (in case it is paused)
  this->toggleMappingPause(false);
}

void HectorMappingRos::pauseMapCallback(const std_srvs::srv::SetBool::Request::SharedPtr req,
                                        std_srvs::srv::SetBool::Response::SharedPtr res)
{
  this->toggleMappingPause(req->data);
  res->success = true;
}

void HectorMappingRos::publishMap(MapPublisherContainer& mapPublisher, const hectorslam::GridMap& gridMap, rclcpp::Time timestamp, MapLockerInterface* mapMutex)
{
  nav_msgs::srv::GetMap::Response& map_ (mapPublisher.map_);

  //only update map if it changed
  if (lastGetMapUpdateIndex != gridMap.getUpdateIndex())
  {

    int sizeX = gridMap.getSizeX();
    int sizeY = gridMap.getSizeY();

    int size = sizeX * sizeY;

    std::vector<int8_t>& data = map_.map.data;

    //std::vector contents are guaranteed to be contiguous, use memset to set all to unknown to save time in loop
    memset(&data[0], -1, sizeof(int8_t) * size);

    if (mapMutex)
    {
      mapMutex->lockMap();
    }

    for(int i=0; i < size; ++i)
    {
      if(gridMap.isFree(i))
      {
        data[i] = 0;
      }
      else if (gridMap.isOccupied(i))
      {
        data[i] = 100;
      }
    }

    lastGetMapUpdateIndex = gridMap.getUpdateIndex();

    if (mapMutex)
    {
      mapMutex->unlockMap();
    }
  }

  map_.map.header.stamp = timestamp;

  mapPublisher.mapPublisher_->publish(map_.map);
}

void HectorMappingRos::rosLaserScanToDataContainer(const sensor_msgs::msg::LaserScan& scan, hectorslam::DataContainer& dataContainer, float scaleToMap)
{
  size_t size = scan.ranges.size();

  float angle = scan.angle_min;

  dataContainer.clear();

  dataContainer.setOrigo(Eigen::Vector2f::Zero());

  float maxRangeForContainer = scan.range_max - 0.1f;

  for (size_t i = 0; i < size; ++i)
  {
    float dist = scan.ranges[i];

    if ( (dist > scan.range_min) && (dist < maxRangeForContainer))
    {
      dist *= scaleToMap;
      dataContainer.add(Eigen::Vector2f(cos(angle) * dist, sin(angle) * dist));
    }

    angle += scan.angle_increment;
  }
}

void HectorMappingRos::rosPointCloudToDataContainer(const sensor_msgs::msg::PointCloud& pointCloud, const tf2::Transform& laserTransform, hectorslam::DataContainer& dataContainer, float scaleToMap)
{
  size_t size = pointCloud.points.size();

  dataContainer.clear();

  tf2::Vector3 laserPos (laserTransform.getOrigin());
  dataContainer.setOrigo(Eigen::Vector2f(laserPos.x(), laserPos.y())*scaleToMap);

  for (size_t i = 0; i < size; ++i)
  {

    const geometry_msgs::msg::Point32& currPoint(pointCloud.points[i]);

    float dist_sqr = currPoint.x*currPoint.x + currPoint.y* currPoint.y;

    if ( (dist_sqr > p_sqr_laser_min_dist_) && (dist_sqr < p_sqr_laser_max_dist_) ){

      if ( (currPoint.x < 0.0f) && (dist_sqr < 0.50f)){
        continue;
      }

      tf2::Vector3 pointPosBaseFrame(laserTransform * tf2::Vector3(currPoint.x, currPoint.y, currPoint.z));

      float pointPosLaserFrameZ = pointPosBaseFrame.z() - laserPos.z();

      if (pointPosLaserFrameZ > p_laser_z_min_value_ && pointPosLaserFrameZ < p_laser_z_max_value_)
      {
        dataContainer.add(Eigen::Vector2f(pointPosBaseFrame.x(),pointPosBaseFrame.y())*scaleToMap);
      }
    }
  }
}

void HectorMappingRos::setServiceGetMapData(nav_msgs::srv::GetMap::Response& map_, const hectorslam::GridMap& gridMap)
{
  Eigen::Vector2f mapOrigin (gridMap.getWorldCoords(Eigen::Vector2f::Zero()));
  mapOrigin.array() -= gridMap.getCellLength()/1000*0.5f;

  map_.map.info.origin.position.x = mapOrigin.x();
  map_.map.info.origin.position.y = mapOrigin.y();
  map_.map.info.origin.orientation.w = 1.0;

  map_.map.info.resolution = gridMap.getCellLength();

  map_.map.info.width = gridMap.getSizeX();
  map_.map.info.height = gridMap.getSizeY();

  map_.map.header.frame_id = p_map_frame_;
  map_.map.data.resize(map_.map.info.width * map_.map.info.height);
}

void HectorMappingRos::publishMapLoop()
{
  // One iteration of the former ROS 1 loop; the timer supplies the rate.
  rclcpp::Time mapTime (this->now());
  publishMap(mapPubContainer[0],slamProcessor->getGridMap(0), mapTime, slamProcessor->getMapMutex(0));
}

void HectorMappingRos::staticMapCallback(const nav_msgs::msg::OccupancyGrid&)
{

}

void HectorMappingRos::initialPoseCallback(const geometry_msgs::msg::PoseWithCovarianceStamped::ConstSharedPtr& msg)
{
  this->resetPose(msg->pose.pose);
}

void HectorMappingRos::toggleMappingPause(bool pause)
{
  // Pause/unpause
  if (pause && !pause_scan_processing_)
  {
    RCLCPP_INFO(get_logger(), "[HectorSM]: Mapping paused");
  }
  else if (!pause && pause_scan_processing_)
  {
    RCLCPP_INFO(get_logger(), "[HectorSM]: Mapping no longer paused");
  }
  pause_scan_processing_ = pause;
}

void HectorMappingRos::resetPose(const geometry_msgs::msg::Pose &pose)
{
  initial_pose_set_ = true;
  initial_pose_ = Eigen::Vector3f(pose.position.x, pose.position.y, util::getYawFromQuat(pose.orientation));
  RCLCPP_INFO(get_logger(), "[HectorSM]: Setting initial pose with world coords x: %f y: %f yaw: %f",
           initial_pose_[0], initial_pose_[1], initial_pose_[2]);
}
