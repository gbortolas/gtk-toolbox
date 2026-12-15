VERSION := 1.0.4

.PHONY: install uninstall deb appimage dist clean test

install:
	./wallpaper-slideshow/install.sh

uninstall:
	./wallpaper-slideshow/uninstall.sh

deb:
	./wallpaper-slideshow/packaging/build-deb.sh $(VERSION)

appimage:
	./wallpaper-slideshow/packaging/build-appimage.sh $(VERSION)

dist: deb appimage

test:
	python3 -m py_compile wallpaper-slideshow/bin/wallpaper-slideshow-ui
	bash -n wallpaper-slideshow/bin/wallpaper-slideshow
	@echo "sintaxe ok"

clean:
	rm -rf dist