const onFormSubmit = async (e) => {
	e.preventDefault();

	const jsonCheckbox = document.querySelector(
		'input[type="checkbox"][name="json"]'
	);
	jsonCheckbox.checked = true;
	
	const form = document.querySelector('form');
	const formData = new FormData(form);

	const submitButton = document.querySelector('.submit-button');
	submitButton.querySelector("span").hidden = true;
	submitButton.querySelector("img").hidden = false;
	submitButton.disabled = true;

	const response = await fetch(form.action, {
		method: form.method,
        headers: {
            "X-Timezone-Offset": new Date().getTimezoneOffset()
        },
		body: formData,
	}).catch((e) => {
		// We were probably redirected to /login?
		window.location.href = '/login';
	});

	if (response.redirected) {
		window.location.href = response.url;
		return;
	}

	const json = await response.json();

	if (json.redirect) {
		window.location.href = json.redirect;
	} else if (json.path) {
		window.location.href = json.path;
		// if we don't actually change page, go home
		setTimeout(() => {
			window.location.href = "/";
		}, 1000)
	} else if (json.error) {
		const errorDiv = document.querySelector('div.error');
		errorDiv.innerHTML = json.error;
		errorDiv.classList.remove('hidden');
	}

	submitButton.querySelector("span").hidden = false;
	submitButton.querySelector("img").hidden = true;
	submitButton.disabled = false;
};

const validate = () => {
	const fileInput = document.querySelector('.file-upload');
	const hasFile = fileInput.files.length > 0;

	const customFilenameRadio = document.querySelector('#filename-custom');
	const customFilenameInput = document.querySelector(
		'input[name="custom-filename"]'
	);
	const missingCustomFilename =
		customFilenameRadio.checked &&
		customFilenameInput.value.trim().length === 0;

	const submitButton = document.querySelector('.submit-button');
	submitButton.disabled = !hasFile || missingCustomFilename;
};

const onCustomFilenameChanged = (e) => {
	const radioButton = document.getElementById('filename-custom');
	radioButton.checked = true;

	// e.target.value = e.target.value.replace(' ', '_');

	validate();
};

const validFilenameCharacters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.-_'.split('');

const onCustomFilenameBeforeInput = (e) => {
	const input = e.data ?? '';
	const valid = input
		.split('')
		.every((c) => validFilenameCharacters.includes(c) || c === ' ');
	if (!valid) {
		e.preventDefault();
		return false;
	}
	return true;
};

const onFilenameChanged = (e) => {
	localStorage.setItem('filename', e.target.value);
};

window.addEventListener('DOMContentLoaded', () => {
	document.querySelector('form').addEventListener('submit', onFormSubmit);

	document
		.querySelector('input[name="file"]')
		.addEventListener('change', validate);

	const customFilenameInput = document.querySelector(
		'input[name="custom-filename"]'
	);
	customFilenameInput.addEventListener('change', onCustomFilenameChanged);
	customFilenameInput.addEventListener('mouseup', onCustomFilenameChanged);
	customFilenameInput.addEventListener('keyup', onCustomFilenameChanged);
	customFilenameInput.addEventListener(
		'beforeinput',
		onCustomFilenameBeforeInput
	);

	validate();

	document.querySelectorAll('input[name="filename"]').forEach((el) => {
		el.addEventListener('change', onFilenameChanged);
		el.addEventListener('change', validate);
	});

	const restoreTo = localStorage.getItem('filename');
	if (restoreTo) {
		const radioButton = document.querySelector(
			`input[name="filename"][value="${restoreTo}"]`
		);

		if (radioButton) {
			radioButton.checked = true;
		}
	}
});

window.addEventListener('drop', (e) => {
	e.preventDefault();

	const files = e.dataTransfer.files;
	document.querySelector('input[type="file"]').files = files;

	validate();
});

window.addEventListener('dragover', (e) => {
	e.preventDefault();
});

window.addEventListener('paste', (e) => {
	if (e.clipboardData.files.length) {
		// some firefox bug causes the clipboardData fileList to disappear once
		// it gets put in the <input>. making a new DataTransfer like this works fine
		let dt = new DataTransfer();
		dt.items.add(e.clipboardData.files.item(0));
		document.querySelector('input[type="file"]').files = dt.files;
	}
	validate();
});


function formatDate(date) {
    const yyyy = date.getFullYear();
    const mm = String(date.getMonth() + 1).padStart(2, '0');
    const dd = String(date.getDate()).padStart(2, '0');
    const hh = String(date.getHours()).padStart(2, '0');
    const min = String(date.getMinutes()).padStart(2, '0');
    const ss = String(date.getSeconds()).padStart(2, '0');
    return `${yyyy}-${mm}-${dd}_${hh}-${min}-${ss}`;
}

const setCustom = (preset) => {
	
	const customFilenameInput = document.querySelector(
		'input[name="custom-filename"]'
	);
	const fileInput = document.querySelector('.file-upload');

	const file = fileInput.files[0];
	if (!file) {
		return
	}

	if (preset == "mtime") {
		const mtime = new Date(file.lastModified);
		const name = formatDate(mtime);
		customFilenameInput.value = name;
	} else if (preset == "+mtime") {
		const mtime = new Date(file.lastModified);
		const name = formatDate(mtime);
		customFilenameInput.value += name;
	} else if (preset == "rand") {
		const name = Math.floor(100000 + Math.random() * 900000)
		customFilenameInput.value = name;
	} else {
		return;
	}

	
	onCustomFilenameChanged()
}
