Close all the other resources and the resource manager when closing one resource
fails in ``ResourceManager.close()``, for example because the instrument was
unplugged. The error is still raised afterwards.
