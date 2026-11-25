#!/bin/sh
[ "$(sh bin/greet --version)" = "$(cat VERSION)" ]
