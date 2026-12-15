VERSION := 2.0.0

.PHONY: deb test clean

deb:
	./wallpaper-slideshow/packaging/build-deb.sh $(VERSION)

test:
	python3 -m py_compile wallpaper-slideshow/bin/wallpaper-slideshow-ui
	bash -n wallpaper-slideshow/bin/wallpaper-slideshow
	@echo "sintaxe ok"

clean:
	rm -rf dist