// demo module
module example.com/demo

go 1.22

require github.com/golang/protobuf v1.5.4

require (
	github.com/spf13/cobra v1.8.0
	github.com/mitchellh/go-homedir v1.1.0 // indirect
	example.com/internal/tools v0.0.0-00010101000000-000000000000
)

replace example.com/internal/tools => ./tools

replace (
	github.com/spf13/cobra v1.8.0 => github.com/spf13/cobra v1.8.1
)
