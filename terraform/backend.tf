# The state is in Garage (database/garage), still encrypted (versions.tf). The
# endpoint (AWS_ENDPOINT_URL_S3) and key (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY)
# come from the environment: the cluster and a laptop use another address. Only
# Atlantis locks it, so don't run an apply by hand while Atlantis runs one
terraform {
  backend "s3" {
    bucket = "tofu-state"
    key    = "home-ops.tfstate"
    region = "garage"

    use_path_style              = true
    skip_credentials_validation = true
    skip_metadata_api_check     = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_s3_checksum            = true
  }
}
