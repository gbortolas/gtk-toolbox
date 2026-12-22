VERSION := 3.0.0

.PHONY: deb test clean

deb:
	./wallpaper-slideshow/packaging/build-deb.sh $(VERSION)

test:
	cd wallpaper-slideshow && python3 -m unittest discover -s tests -v
	bash -n wallpaper-slideshow/packaging/build-deb.sh
	@echo "sintaxe ok"

clean:
	rm -rf dist