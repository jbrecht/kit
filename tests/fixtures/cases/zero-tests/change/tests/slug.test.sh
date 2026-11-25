#!/bin/sh
[ "$(sh bin/slug 'Hello World')" = "hello-world" ] &&
[ "$(sh bin/slug 'Hello, World!')" = "hello-world" ] &&
[ "$(sh bin/slug '  Ada  ')" = "ada" ]
