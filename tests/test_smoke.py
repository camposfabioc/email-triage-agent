def test_package_imports() -> None:
    import emailtriage

    assert hasattr(emailtriage, "__version__")


def test_main_module_imports() -> None:
    from emailtriage import main

    assert callable(main.main)
