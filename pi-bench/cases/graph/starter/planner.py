def ready_jobs(dependencies, completed):
    done = set(completed)
    return sorted(name for name, needs in dependencies.items()
                  if name not in done and all(dep in done for dep in needs))
