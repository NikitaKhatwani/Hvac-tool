"""Monitoring infrastructure stack - CloudWatch dashboards and alarms."""

from typing import TYPE_CHECKING, Any, cast

from aws_cdk import CfnOutput, Duration, Stack
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_rds as rds
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as sns_subscriptions
from constructs import Construct

if TYPE_CHECKING:
    from aws_cdk.aws_cloudwatch import IAlarmAction
    from aws_cdk.aws_sns import ITopic, ITopicSubscription


class MonitoringStack(Stack):
    """
    Creates CloudWatch dashboards and alarms for monitoring.

    Components:
    - CloudWatch Dashboard with key metrics
    - Alarms for critical conditions (high CPU, errors, latency)
    - SNS topic for alarm notifications
    """

    def __init__(
        self: "MonitoringStack",
        scope: Construct,
        construct_id: str,
        alb: elbv2.ApplicationLoadBalancer,
        ecs_services: dict[str, ecs.FargateService],
        database: rds.DatabaseInstance,
        project_name: str,
        environment_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # SNS Topic for alarms
        alarm_topic = sns.Topic(
            self,
            "AlarmTopic",
            topic_name=f"{project_name}-{environment_name}-alarms",
            display_name=f"Alarms for {project_name} {environment_name}",
        )

        # Add email subscription (configure via context or parameter)
        alarm_email = self.node.try_get_context("alarm_email")
        if alarm_email:
            alarm_topic.add_subscription(
                cast("ITopicSubscription", sns_subscriptions.EmailSubscription(alarm_email))
            )

        # CloudWatch Dashboard
        dashboard = cloudwatch.Dashboard(
            self,
            "Dashboard",
            dashboard_name=f"{project_name}-{environment_name}",
        )

        # --- ALB Metrics ---
        alb_request_count = cloudwatch.Metric(
            namespace="AWS/ApplicationELB",
            metric_name="RequestCount",
            dimensions_map={
                "LoadBalancer": alb.load_balancer_full_name,
            },
            statistic="Sum",
            period=Duration.minutes(5),
        )

        alb_target_response_time = cloudwatch.Metric(
            namespace="AWS/ApplicationELB",
            metric_name="TargetResponseTime",
            dimensions_map={
                "LoadBalancer": alb.load_balancer_full_name,
            },
            statistic="Average",
            period=Duration.minutes(5),
        )

        alb_5xx_count = cloudwatch.Metric(
            namespace="AWS/ApplicationELB",
            metric_name="HTTPCode_Target_5XX_Count",
            dimensions_map={
                "LoadBalancer": alb.load_balancer_full_name,
            },
            statistic="Sum",
            period=Duration.minutes(5),
        )

        # ALB Alarms
        cloudwatch.Alarm(
            self,
            "ALBHighLatency",
            alarm_name=f"{project_name}-{environment_name}-alb-high-latency",
            metric=alb_target_response_time,
            threshold=2.0,  # 2 seconds
            evaluation_periods=2,
            datapoints_to_alarm=2,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ).add_alarm_action(cast("IAlarmAction", cw_actions.SnsAction(cast("ITopic", alarm_topic))))

        cloudwatch.Alarm(
            self,
            "ALBHigh5XXRate",
            alarm_name=f"{project_name}-{environment_name}-alb-high-5xx",
            metric=alb_5xx_count,
            threshold=10,
            evaluation_periods=2,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ).add_alarm_action(cast("IAlarmAction", cw_actions.SnsAction(cast("ITopic", alarm_topic))))

        # --- ECS Service Metrics ---
        for service_name, service in ecs_services.items():
            cpu_metric = service.metric_cpu_utilization(period=Duration.minutes(5))
            memory_metric = service.metric_memory_utilization(period=Duration.minutes(5))

            # CPU Alarm
            cloudwatch.Alarm(
                self,
                f"{service_name.upper()}HighCPU",
                alarm_name=f"{project_name}-{environment_name}-{service_name}-high-cpu",
                metric=cpu_metric,
                threshold=80,
                evaluation_periods=2,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            ).add_alarm_action(
                cast("IAlarmAction", cw_actions.SnsAction(cast("ITopic", alarm_topic)))
            )

            # Memory Alarm
            cloudwatch.Alarm(
                self,
                f"{service_name.upper()}HighMemory",
                alarm_name=f"{project_name}-{environment_name}-{service_name}-high-memory",
                metric=memory_metric,
                threshold=80,
                evaluation_periods=2,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            ).add_alarm_action(
                cast("IAlarmAction", cw_actions.SnsAction(cast("ITopic", alarm_topic)))
            )

        # --- RDS Metrics ---
        db_cpu = database.metric_cpu_utilization(period=Duration.minutes(5))
        db_connections = database.metric_database_connections(period=Duration.minutes(5))
        db_free_storage = cloudwatch.Metric(
            namespace="AWS/RDS",
            metric_name="FreeStorageSpace",
            dimensions_map={
                "DBInstanceIdentifier": database.instance_identifier,
            },
            statistic="Average",
            period=Duration.minutes(5),
        )

        # RDS Alarms
        cloudwatch.Alarm(
            self,
            "RDSHighCPU",
            alarm_name=f"{project_name}-{environment_name}-rds-high-cpu",
            metric=db_cpu,
            threshold=80,
            evaluation_periods=2,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ).add_alarm_action(cast("IAlarmAction", cw_actions.SnsAction(cast("ITopic", alarm_topic))))

        cloudwatch.Alarm(
            self,
            "RDSLowStorage",
            alarm_name=f"{project_name}-{environment_name}-rds-low-storage",
            metric=db_free_storage,
            threshold=10 * 1024 * 1024 * 1024,  # 10GB
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.LESS_THAN_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ).add_alarm_action(cast("IAlarmAction", cw_actions.SnsAction(cast("ITopic", alarm_topic))))

        # --- Dashboard Widgets ---

        # ALB Section
        dashboard.add_widgets(
            cloudwatch.TextWidget(
                markdown="# Application Load Balancer",
                width=24,
                height=1,
            )
        )
        dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title="ALB Request Count",
                left=[alb_request_count],
                width=12,
                height=6,
            ),
            cloudwatch.GraphWidget(
                title="ALB Response Time",
                left=[alb_target_response_time],
                width=12,
                height=6,
            ),
        )
        dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title="ALB 5XX Errors",
                left=[alb_5xx_count],
                width=12,
                height=6,
            ),
        )

        # ECS Services Section
        dashboard.add_widgets(
            cloudwatch.TextWidget(
                markdown="# ECS Services",
                width=24,
                height=1,
            )
        )

        # Add metrics for each service
        for service_name, service in ecs_services.items():
            dashboard.add_widgets(
                cloudwatch.GraphWidget(
                    title=f"{service_name.upper()} CPU/Memory",
                    left=[service.metric_cpu_utilization()],
                    right=[service.metric_memory_utilization()],
                    width=8,
                    height=6,
                ),
            )

        # Database Section
        dashboard.add_widgets(
            cloudwatch.TextWidget(
                markdown="# Database (RDS)",
                width=24,
                height=1,
            )
        )
        dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title="RDS CPU Utilization",
                left=[db_cpu],
                width=12,
                height=6,
            ),
            cloudwatch.GraphWidget(
                title="RDS Connections",
                left=[db_connections],
                width=12,
                height=6,
            ),
        )
        dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title="RDS Free Storage",
                left=[db_free_storage],
                width=12,
                height=6,
            ),
        )

        # Outputs
        CfnOutput(
            self,
            "DashboardURL",
            value=f"https://console.aws.amazon.com/cloudwatch/home?region={self.region}#dashboards:name={dashboard.dashboard_name}",
            description="CloudWatch Dashboard URL",
        )
        CfnOutput(
            self,
            "AlarmTopicArn",
            value=alarm_topic.topic_arn,
            description="SNS Topic ARN for alarms",
            export_name=f"{project_name}-{environment_name}-alarm-topic-arn",
        )
