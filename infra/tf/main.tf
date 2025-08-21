# Create a virtual cluster
resource "warpstream_virtual_cluster" "kds_test" {
  name = "vcn_kds_test"
  tier = "dev"
  configuration = {
    auto_create_topic        = true
    default_num_partitions   = 3
    default_retention_millis = 86400000
    enable_acls              = false
  }
  cloud = {
    provider = "aws"
    region   = "ap-southeast-1"
  }
}

resource "warpstream_schema_registry" "kds_test_schema_registry" {
  name = "vcn_sr_kds_test_schema_registry"
  cloud = {
    provider = "aws"
    region   = "ap-southeast-1"
  }
}