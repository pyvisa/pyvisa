Raise ``ValueError`` for ASCII data that cannot be parsed when returning a NumPy
array with NumPy < 2.3, instead of silently returning only the values before it.
Return an empty array for an empty answer, instead of ``[-1.0]``.
