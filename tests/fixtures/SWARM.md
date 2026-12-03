## @preamble
You are part of a swarm working on {{root}}. Stay in your lane and keep
{{owns}} tidy.

## @meta
project: Swarm Demo
tagline: Parallel work, one tracker

## @role:backend
Remember to run the backend test suite before you report done.

## api | sonnet | p1 | backend | API Agent
owns: src/api, src/lib
Build the REST API for {{name}} ({{id}}), using {{model}}.

## web | haiku | p1 | frontend | Web Agent
owns: src/web
Build the web client for {{name}} ({{id}}).
