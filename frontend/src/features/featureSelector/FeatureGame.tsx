import { useParams } from 'react-router-dom'
import { useEffect, useState } from 'react'
// import { useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import './FeatureGame.css'
import {getToken} from '../userAuth/api'
// import {getUsername, isLoggedIn, logout} from '../userAuth/api'
import { request } from '../requestHandler'


export function FeatureGame(){
    const { ind } = useParams<{ind: string}>()
    return <FeatureGameContent key={ind} ind={ind} />
}

function FeatureGameContent({ ind }: { ind: string | undefined }){
    const [imageNum, updateImageNum] = useState(1)
    const [filledIn, setFilledIn] = useState(false)
    const [entry, setEntry] = useState('')
    const [images, setImages] = useState<{ id: string, url: string }[]>([])
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)
    const [flash, setFlash] = useState<'correct' | 'wrong' | null>(null)
    const [numCorrect, setNumCorrect] = useState(0)
    const [countriesWrong, setCountriesWrong] = useState<{guess: string, country: string, img_number:number}[]>([])
    const [numImages, setNumImages] = useState(0)
    // const username = getUsername()

    const navigator = useNavigate()

    const countries: Record<string, string> = {"AD" : "andora", "US": "united states"}
    useEffect(() => {
        if (ind === undefined) return
        let cancelled = false
        // Changing the category key restores the initial loading and error states.
        // setLoading(true)
        // setError(null)

        request<{ images: { id: string, url: string }[] }>(
            `/api/features/${ind}/images`,
            "",            
            { method: 'GET' },
            getToken() ?? undefined, 
        )
            .then(data => {
                if (cancelled) return
                setImages(data.images)
                updateImageNum(1)
            })
            .catch(err => { if (!cancelled) setError(err.message) })
            .finally(() => { if (!cancelled) setLoading(false) })

        return () => { cancelled = true }
    }, [ind])

    const currentImage = images[imageNum - 1]
    const finished = !loading && !error && images.length > 0 && imageNum > images.length

    function handleSubmission(e: React.FormEvent<HTMLFormElement>){
        e.preventDefault()

        if (flash || !currentImage) return
        const country_guess = entry.trim()

        const truth = currentImage.url.split('__')
        const sub = truth[0].split('/')
        const country_initials: string = sub.at(-1)!
        
        if (!Object.hasOwn(countries, country_initials!)){
            setError("Initials not found")
        }
        const country_name: string = countries[country_initials]
        const normalized_guess = country_guess.trim().toLowerCase().replace(/[^a-z]/g, '')

        console.log(country_name)
        console.log(normalized_guess)
        if (country_name === normalized_guess){
            setNumCorrect(numCorrect + 1)
        }
        else{
            setCountriesWrong([...countriesWrong, {guess: normalized_guess, country: country_name, img_number: imageNum}])
        }
        setFlash(country_name === normalized_guess ? 'correct' : 'wrong')

        setTimeout(() => {
            setFlash(null)
            setEntry('')
            setFilledIn(false)
            updateImageNum(n => n + 1)
        }, 600)
        setNumImages(numImages + 1)

    }

    function handleChange(event: React.ChangeEvent<HTMLInputElement>){
        setEntry(event.target.value)
        setFilledIn(event.target.value.trim() !== '')
    }

    if (loading) return <div className="parent-container"><p>Loading...</p></div>
    if (error) return <div className="parent-container"><p>{error}</p></div>
    if (images.length === 0) return <div className="parent-container"><p>No images for this feature yet.</p></div>
    if (finished) return (
        <div className="parent-container">
            <h1>{numCorrect} Correct Out Of {numImages}</h1>
            <div className="wrong-list">
                {Array.from(countriesWrong, (item) =>{
                    return (
                        <div className="wrong-box">
                            <span>Number: {item.img_number}</span>
                            <span>{item.guess}</span>
                            <span>{item.country}</span>
                        </div>
                    )
                })}
            </div>
            <button onClick={() => navigator(`/HomePage`)}>Return to Homepage</button>
        </div>
        
    )

    return (
        <div className="parent-container">
            {flash && <div className={`flash flash-${flash}`} />}
            <h1>Image {imageNum}</h1>
            {currentImage
                ? <img className="game-image" src={`/api${currentImage.url}`} alt={`Image ${imageNum}`} />
                : <p>Loading...</p>}
            <img className="game-image" src={currentImage.url} alt={`Image ${imageNum}`} />

            <div>
                <form onSubmit={handleSubmission}>
                    <label>Country:</label>
                    <input type="text" name="country_guess" value={entry} onChange={handleChange} />
                    <button className="submission-button" disabled={!filledIn} type="submit">Submit</button>
                </form>
            </div>
        </div>
    )
}
