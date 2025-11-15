"""Compute infrastructure stack - ECS Fargate cluster, ALB, services."""

from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr as ecr
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_efs as efs
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_servicediscovery as servicediscovery
from constructs import Construct

if TYPE_CHECKING:
    from aws_cdk.aws_iam import IPrincipal, IRole


class ComputeStack(Stack):
    """
    Creates ECS Fargate cluster with API, Worker, UI, and Redis services.

    Architecture:
    - ALB routes traffic to API and UI services
    - API service (FastAPI) - public-facing via ALB
    - UI service (Streamlit) - public-facing via ALB
    - Worker service (Celery) - background tasks, not exposed
    - Redis service - in-cluster task queue and cache
    - All services mount EFS for shared artifacts (except Redis)
    - Secrets injected from Secrets Manager
    """

    def __init__(
        self: "ComputeStack",
        scope: Construct,
        construct_id: str,
        vpc: ec2.Vpc,
        database: rds.DatabaseInstance,
        file_system: efs.FileSystem,
        artifacts_access_point: efs.AccessPoint,
        ecr_repositories: dict[str, ecr.Repository],
        project_name: str,
        environment_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Determine if we should use pre-built images from ECR (CI/CD mode)
        # or build images from source using DockerImageAsset (local dev mode)
        self.use_prebuilt_images = self.node.try_get_context("use_prebuilt_images")
        if self.use_prebuilt_images is None:
            self.use_prebuilt_images = False  # Default to building from source

        # Make platform architecture configurable via context
        # Defaults to arm64 for cost savings on Graviton instances
        platform_arch = self.node.try_get_context("platform") or "arm64"
        self.docker_platform = (
            ecr_assets.Platform.LINUX_ARM64
            if platform_arch == "arm64"
            else ecr_assets.Platform.LINUX_AMD64
        )
        self.cpu_architecture = (
            ecs.CpuArchitecture.ARM64 if platform_arch == "arm64" else ecs.CpuArchitecture.X86_64
        )
        # EnergyPlus platform string for Dockerfile build arg
        # Format: Linux-Ubuntu22.04-{arm64|x86_64}
        self.energyplus_platform = (
            "Linux-Ubuntu22.04-arm64" if platform_arch == "arm64" else "Linux-Ubuntu22.04-x86_64"
        )

        # Store references for image building
        self.ecr_repositories = ecr_repositories
        self.environment_name = environment_name

        # ECS Cluster with Service Discovery
        cluster = ecs.Cluster(
            self,
            "Cluster",
            cluster_name=f"{project_name}-{environment_name}",
            vpc=vpc,
            container_insights=environment_name == "prod",
            default_cloud_map_namespace=ecs.CloudMapNamespaceOptions(
                name="local",
                type=servicediscovery.NamespaceType.DNS_PRIVATE,
                vpc=vpc,
            ),
        )

        # Helper function to get container images (either from ECR or build from source)
        def get_container_image(service_name: str) -> ecs.ContainerImage:
            """
            Get container image for a service, either from pre-built ECR image or by building from source.

            Args:
                service_name: Name of the service (api, worker, ui, redis)

            Returns:
                ContainerImage instance configured for the deployment mode
            """
            if self.use_prebuilt_images:
                # CI/CD mode: Use pre-built image from ECR
                return ecs.ContainerImage.from_ecr_repository(
                    self.ecr_repositories[service_name], tag=self.environment_name
                )
            else:
                # Local dev mode: Build from Dockerfile using DockerImageAsset
                # Get the project root (two levels up from infra/cdk/)
                cdk_dir = Path(__file__).parent.parent
                project_root = cdk_dir.parent.parent
                dockerfile_path = f"infra/docker/Dockerfile.{service_name}"

                # Build arguments for worker service (EnergyPlus platform)
                build_args = {}
                if service_name == "worker":
                    build_args["PLATFORM"] = self.energyplus_platform

                return ecs.ContainerImage.from_asset(
                    directory=str(project_root),
                    file=dockerfile_path,
                    platform=self.docker_platform,  # Configurable via context
                    build_args=build_args if build_args else None,
                    exclude=[".venv", "artifacts", "cdk.out"],  # Exclude unnecessary files
                )

        # Application Load Balancer
        self.alb = elbv2.ApplicationLoadBalancer(
            self,
            "ALB",
            vpc=vpc,
            internet_facing=True,
            load_balancer_name=f"{project_name}-{environment_name}",
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
        )

        # ALB Security Group
        alb_security_group = ec2.SecurityGroup(
            self,
            "ALBSecurityGroup",
            vpc=vpc,
            description="Security group for Application Load Balancer",
            allow_all_outbound=True,
        )
        alb_security_group.add_ingress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(80), "Allow HTTP from anywhere"
        )
        alb_security_group.add_ingress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "Allow HTTPS from anywhere"
        )

        # ECS Tasks Security Group
        ecs_security_group = ec2.SecurityGroup(
            self,
            "ECSSecurityGroup",
            vpc=vpc,
            description="Security group for ECS tasks",
            allow_all_outbound=True,
        )
        ecs_security_group.add_ingress_rule(
            alb_security_group, ec2.Port.tcp(8000), "Allow API traffic from ALB"
        )
        ecs_security_group.add_ingress_rule(
            alb_security_group, ec2.Port.tcp(8501), "Allow UI traffic from ALB"
        )
        # Allow Redis traffic between ECS tasks
        ecs_security_group.add_ingress_rule(
            ecs_security_group, ec2.Port.tcp(6379), "Allow Redis traffic from ECS tasks"
        )

        # Allow ECS tasks to access RDS
        ecs_security_group.add_egress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(5432), "Allow PostgreSQL to RDS"
        )

        # Allow ECS tasks to access EFS
        ecs_security_group.add_egress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(2049), "Allow NFS to EFS"
        )

        # Environment variables (non-sensitive)
        common_environment = {
            "LOG_LEVEL": "INFO",
            "artifacts_base_path": "/mnt/efs/artifacts",
            "OTEL_ENABLED": "false",  # Enable in production if needed
        }

        # Secrets (sensitive data from Secrets Manager and RDS)
        # Use RDS secret directly (contains username and password)
        common_secrets = {}
        if database.secret:
            common_secrets["DATABASE_URL"] = ecs.Secret.from_secrets_manager(
                database.secret,
                field=None,  # Will use entire secret JSON
            )

        # Redis URL (using service discovery DNS)
        # The Redis service will be registered at redis.local in the Cloud Map namespace
        redis_url = "redis://redis.local:6379/0"

        # EFS Volume configuration
        efs_volume_name = "artifacts"
        efs_volume_config = ecs.Volume(
            name=efs_volume_name,
            efs_volume_configuration=ecs.EfsVolumeConfiguration(
                file_system_id=file_system.file_system_id,
                transit_encryption="ENABLED",
                authorization_config=ecs.AuthorizationConfig(
                    access_point_id=artifacts_access_point.access_point_id,
                    iam="ENABLED",
                ),
            ),
        )

        # Task Execution Role (for pulling images, writing logs)
        task_execution_role = iam.Role(
            self,
            "TaskExecutionRole",
            assumed_by=cast("IPrincipal", iam.ServicePrincipal("ecs-tasks.amazonaws.com")),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonECSTaskExecutionRolePolicy"
                )
            ],
        )
        # Grant access to RDS secret
        if database.secret:
            database.secret.grant_read(task_execution_role)

        # Task Role (for application permissions - S3, EFS, etc.)
        task_role = iam.Role(
            self,
            "TaskRole",
            assumed_by=cast("IPrincipal", iam.ServicePrincipal("ecs-tasks.amazonaws.com")),
        )
        # Grant EFS permissions
        file_system.grant_root_access(task_role)
        file_system.grant(
            task_execution_role,
            "elasticfilesystem:ClientMount",
            "elasticfilesystem:ClientWrite",
        )

        # --- Redis Service ---
        # Simple Redis container for Celery broker/backend
        # Uses official Redis Alpine image for minimal footprint

        redis_task_def = ecs.FargateTaskDefinition(
            self,
            "RedisTaskDef",
            family=f"{project_name}-{environment_name}-redis",
            cpu=256,  # 0.25 vCPU
            memory_limit_mib=512,  # 512 MB
            execution_role=cast("IRole", task_execution_role),
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=self.cpu_architecture,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            ),
        )

        redis_log_group = logs.LogGroup(
            self,
            "RedisLogGroup",
            log_group_name=f"/ecs/{project_name}-{environment_name}-redis",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        redis_container = redis_task_def.add_container(
            "redis",
            container_name="redis",
            # Use Redis image copied into private ECR via Docker asset (works without internet access)
            image=get_container_image("redis"),
            logging=ecs.LogDriver.aws_logs(
                stream_prefix="redis",
                log_group=redis_log_group,
            ),
            # Redis command with basic configuration
            command=[
                "redis-server",
                "--maxmemory",
                "384mb",  # Leave some headroom from 512MB
                "--maxmemory-policy",
                "allkeys-lru",  # Evict least recently used keys
                "--appendonly",
                "no",  # No persistence (ephemeral task queue)
                "--save",
                "",  # Disable RDB snapshots
            ],
            health_check=ecs.HealthCheck(
                command=["CMD-SHELL", "redis-cli ping || exit 1"],
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
                retries=3,
                start_period=Duration.seconds(10),
            ),
        )
        redis_container.add_port_mappings(
            ecs.PortMapping(container_port=6379, protocol=ecs.Protocol.TCP)
        )

        # Deploy Redis service with service discovery
        redis_service = ecs.FargateService(
            self,
            "RedisService",
            cluster=cluster,
            task_definition=redis_task_def,
            service_name=f"{project_name}-{environment_name}-redis",
            desired_count=1,  # Single instance (not clustered)
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[ecs_security_group],
            enable_execute_command=True,
            # Register in Cloud Map for service discovery
            cloud_map_options=ecs.CloudMapOptions(
                name="redis",  # Will be accessible as redis.local
                dns_record_type=servicediscovery.DnsRecordType.A,
                dns_ttl=Duration.seconds(10),
            ),
        )

        # --- API Service ---
        api_task_def = ecs.FargateTaskDefinition(
            self,
            "APITaskDef",
            family=f"{project_name}-{environment_name}-api",
            cpu=512,
            memory_limit_mib=1024,
            execution_role=cast("IRole", task_execution_role),
            task_role=cast("IRole", task_role),
            volumes=[efs_volume_config],
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=self.cpu_architecture,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            ),
        )

        api_log_group = logs.LogGroup(
            self,
            "APILogGroup",
            log_group_name=f"/ecs/{project_name}-{environment_name}-api",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        api_container = api_task_def.add_container(
            "api",
            container_name="api",
            image=get_container_image("api"),
            logging=ecs.LogDriver.aws_logs(
                stream_prefix="api",
                log_group=api_log_group,
            ),
            environment={
                **common_environment,
                "REDIS_URL": redis_url,
                "CELERY_BROKER_URL": redis_url,
                "CELERY_RESULT_BACKEND": redis_url,
                "API_PREFIX": "/api",
            },
            secrets=common_secrets,
            health_check=ecs.HealthCheck(
                command=["CMD-SHELL", "curl -f http://localhost:8000/api/healthz || exit 1"],
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
                retries=3,
                start_period=Duration.seconds(10),
            ),
        )
        api_container.add_port_mappings(
            ecs.PortMapping(container_port=8000, protocol=ecs.Protocol.TCP)
        )
        api_container.add_mount_points(
            ecs.MountPoint(
                source_volume=efs_volume_name,
                container_path="/mnt/efs/artifacts",
                read_only=False,
            )
        )

        # Use Fargate Spot for API in dev for cost savings
        # For prod, use regular Fargate for stability
        api_capacity_provider_strategy = []
        if environment_name != "prod":
            # Dev: 100% Spot for maximum savings
            api_capacity_provider_strategy = [
                ecs.CapacityProviderStrategy(
                    capacity_provider="FARGATE_SPOT",
                    weight=100,
                    base=0,
                ),
            ]

        api_service = ecs.FargateService(
            self,
            "APIService",
            cluster=cluster,
            task_definition=api_task_def,
            service_name=f"{project_name}-{environment_name}-api",
            desired_count=2 if environment_name == "prod" else 1,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[ecs_security_group],
            enable_execute_command=True,  # For debugging via ECS Exec
            health_check_grace_period=Duration.seconds(60),
            capacity_provider_strategies=api_capacity_provider_strategy or None,
        )

        # --- UI Service ---
        ui_task_def = ecs.FargateTaskDefinition(
            self,
            "UITaskDef",
            family=f"{project_name}-{environment_name}-ui",
            cpu=256,
            memory_limit_mib=512,
            execution_role=cast("IRole", task_execution_role),
            task_role=cast("IRole", task_role),
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=self.cpu_architecture,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            ),
        )

        ui_log_group = logs.LogGroup(
            self,
            "UILogGroup",
            log_group_name=f"/ecs/{project_name}-{environment_name}-ui",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        ui_container = ui_task_def.add_container(
            "ui",
            container_name="ui",
            image=get_container_image("ui"),
            logging=ecs.LogDriver.aws_logs(
                stream_prefix="ui",
                log_group=ui_log_group,
            ),
            environment={
                "API_HOST": self.alb.load_balancer_dns_name,
                "API_PORT": "80",
            },
        )
        ui_container.add_port_mappings(
            ecs.PortMapping(container_port=8501, protocol=ecs.Protocol.TCP)
        )

        ui_service = ecs.FargateService(
            self,
            "UIService",
            cluster=cluster,
            task_definition=ui_task_def,
            service_name=f"{project_name}-{environment_name}-ui",
            desired_count=1,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[ecs_security_group],
            enable_execute_command=True,
        )

        # --- Worker Service ---
        worker_task_def = ecs.FargateTaskDefinition(
            self,
            "WorkerTaskDef",
            family=f"{project_name}-{environment_name}-worker",
            cpu=2048,  # 2 vCPU for simulations
            memory_limit_mib=4096,  # 4GB RAM
            execution_role=cast("IRole", task_execution_role),
            task_role=cast("IRole", task_role),
            volumes=[efs_volume_config],
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=self.cpu_architecture,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            ),
        )

        worker_log_group = logs.LogGroup(
            self,
            "WorkerLogGroup",
            log_group_name=f"/ecs/{project_name}-{environment_name}-worker",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        worker_container = worker_task_def.add_container(
            "worker",
            container_name="worker",
            image=get_container_image("worker"),
            logging=ecs.LogDriver.aws_logs(
                stream_prefix="worker",
                log_group=worker_log_group,
            ),
            environment={
                **common_environment,
                "REDIS_URL": redis_url,
                "CELERY_BROKER_URL": redis_url,
                "CELERY_RESULT_BACKEND": redis_url,
            },
            secrets=common_secrets,
            health_check=ecs.HealthCheck(
                command=[
                    "CMD-SHELL",
                    "celery -A worker.celery_app inspect ping -d celery@$HOSTNAME || exit 1",
                ],
                interval=Duration.seconds(30),
                timeout=Duration.seconds(10),
                retries=3,
                start_period=Duration.seconds(30),
            ),
        )
        worker_container.add_mount_points(
            ecs.MountPoint(
                source_volume=efs_volume_name,
                container_path="/mnt/efs/artifacts",
                read_only=False,
            )
        )

        # Use Fargate Spot for workers (70% cost savings)
        # Spot is appropriate for workers since tasks can be restarted if interrupted
        worker_capacity_provider_strategy = [
            ecs.CapacityProviderStrategy(
                capacity_provider="FARGATE_SPOT",
                weight=100 if environment_name != "prod" else 70,  # 100% Spot for dev, 70% for prod
                base=0,
            ),
        ]

        # Add regular Fargate for prod as fallback
        if environment_name == "prod":
            worker_capacity_provider_strategy.append(
                ecs.CapacityProviderStrategy(
                    capacity_provider="FARGATE",
                    weight=30,  # 30% regular Fargate for prod stability
                    base=1,  # At least 1 task on regular Fargate
                )
            )

        worker_service = ecs.FargateService(
            self,
            "WorkerService",
            cluster=cluster,
            task_definition=worker_task_def,
            service_name=f"{project_name}-{environment_name}-worker",
            desired_count=2 if environment_name == "prod" else 1,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[ecs_security_group],
            enable_execute_command=True,
            capacity_provider_strategies=worker_capacity_provider_strategy,
        )

        # --- Service Dependencies ---
        # Ensure Redis service is created before services that depend on it
        # This prevents race conditions during initial deployment
        api_service.node.add_dependency(redis_service)
        worker_service.node.add_dependency(redis_service)

        # --- ALB Target Groups and Listeners ---

        # HTTP Listener (port 80)
        http_listener = self.alb.add_listener(
            "HTTPListener",
            port=80,
            protocol=elbv2.ApplicationProtocol.HTTP,
            default_action=elbv2.ListenerAction.fixed_response(
                status_code=404, content_type="text/plain", message_body="Not Found"
            ),
        )

        # API Target Group
        _api_target_group = http_listener.add_targets(
            "APITargetGroup",
            target_group_name=f"{project_name}-{environment_name}-api",
            port=8000,
            protocol=elbv2.ApplicationProtocol.HTTP,
            targets=[api_service],
            health_check=elbv2.HealthCheck(
                path="/api/healthz",
                interval=Duration.seconds(30),
                timeout=Duration.seconds(10),
                healthy_threshold_count=2,
                unhealthy_threshold_count=3,
            ),
            priority=10,
            conditions=[elbv2.ListenerCondition.path_patterns(["/api", "/api/*"])],
        )

        # UI Target Group
        _ui_target_group = http_listener.add_targets(
            "UITargetGroup",
            target_group_name=f"{project_name}-{environment_name}-ui",
            port=8501,
            protocol=elbv2.ApplicationProtocol.HTTP,
            targets=[ui_service],
            health_check=elbv2.HealthCheck(
                path="/_stcore/health",
                interval=Duration.seconds(30),
                timeout=Duration.seconds(10),
                healthy_threshold_count=2,
                unhealthy_threshold_count=3,
            ),
            priority=20,
            conditions=[elbv2.ListenerCondition.path_patterns(["/*"])],
        )

        # Auto-scaling for API service
        api_scaling = api_service.auto_scale_task_count(
            min_capacity=1,
            max_capacity=10 if environment_name == "prod" else 3,
        )
        api_scaling.scale_on_cpu_utilization(
            "APIAutoscaling",
            target_utilization_percent=70,
            scale_in_cooldown=Duration.seconds(300),
            scale_out_cooldown=Duration.seconds(60),
        )

        # Auto-scaling for Worker service based on CPU (could use custom metrics for queue depth)
        worker_scaling = worker_service.auto_scale_task_count(
            min_capacity=1,
            max_capacity=20 if environment_name == "prod" else 5,
        )
        worker_scaling.scale_on_cpu_utilization(
            "WorkerAutoscaling",
            target_utilization_percent=70,
            scale_in_cooldown=Duration.seconds(300),
            scale_out_cooldown=Duration.seconds(60),
        )

        # Store services for monitoring stack
        self.ecs_services = {
            "api": api_service,
            "ui": ui_service,
            "worker": worker_service,
            "redis": redis_service,
        }

        # Outputs
        CfnOutput(
            self,
            "LoadBalancerDNS",
            value=self.alb.load_balancer_dns_name,
            description="Application Load Balancer DNS name",
            export_name=f"{project_name}-{environment_name}-alb-dns",
        )
        CfnOutput(
            self,
            "APIURL",
            value=f"http://{self.alb.load_balancer_dns_name}/api",
            description="API endpoint URL",
        )
        CfnOutput(
            self, "UIURL", value=f"http://{self.alb.load_balancer_dns_name}", description="UI URL"
        )
        CfnOutput(
            self,
            "RedisURL",
            value=redis_url,
            description="Redis connection URL (internal only)",
            export_name=f"{project_name}-{environment_name}-redis-url",
        )
