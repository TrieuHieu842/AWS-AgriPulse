import os

class DynamoDBRepository:
    def __init__(self):
        import boto3

        endpoint = os.getenv("DYNAMODB_ENDPOINT")
        kwargs = {"region_name": os.getenv("AWS_REGION", "ap-southeast-1")}
        if endpoint:
            kwargs["endpoint_url"] = endpoint

        self.resource = boto3.resource("dynamodb", **kwargs)
        self.configuration_table = self.resource.Table(
            os.getenv("CONFIGURATION_TABLE", "")
        )
        self.insights_table = self.resource.Table(
            os.getenv("INSIGHTS_TABLE", "")
        )

    def get_region(self, region_id):
        if not os.getenv("CONFIGURATION_TABLE"):
            return None

        try:
            response = self.configuration_table.get_item(
                Key={"PK": f"REGION#{region_id}", "SK": "META"}
            )
        except Exception:
            return None

        item = response.get("Item")
        if not item or item.get("enabled") is False:
            return None
        return item

    def get_data(self, region_id, data_type):
        if not os.getenv("INSIGHTS_TABLE"):
            return None

        try:
            response = self.insights_table.get_item(
                Key={
                    "PK": f"REGION#{region_id}",
                    "SK": "BRIEFING#LATEST"
                }
            )
        except Exception:
            return None

        item = response.get("Item")
        if not item:
            return None

        item.pop("PK", None)
        item.pop("SK", None)
        item["isFixture"] = False

        if data_type in ("briefing", "price", "weather"):
            return item
        return None
